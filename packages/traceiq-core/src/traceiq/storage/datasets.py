"""Atomic local persistence for CSV dataset snapshots and their metadata."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from traceiq.ingestion import CsvIngestionError, capture_csv_snapshot
from traceiq.models import DatasetFormat, DatasetMetadata


class DatasetStoreError(RuntimeError):
    """Base error raised for snapshot store operations."""


class DuplicateDatasetIdError(DatasetStoreError):
    """Raised when a dataset ID is already present in this store."""


class DatasetNotFoundError(DatasetStoreError):
    """Raised when a requested dataset ID is not present in this store."""


class DatasetSourceError(DatasetStoreError):
    """Raised when a CSV source cannot be captured as a stable UTF-8 snapshot."""


_DATASET_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class DatasetStore:
    """Persist immutable CSV snapshots under a root directory.

    The directory contains ``datasets.sqlite3`` and a ``snapshots`` subdirectory.
    Snapshot bytes are copied and hashed in bounded chunks; CSV structure and analysis
    remain owned by the ingestion and reporting layers.
    """

    def __init__(self, storage_dir: str | Path) -> None:
        root = Path(storage_dir).expanduser()
        try:
            root.mkdir(parents=True, exist_ok=True)
            self.storage_dir = root.resolve(strict=True)
            self.snapshot_dir = self.storage_dir / "snapshots"
            self.snapshot_dir.mkdir(exist_ok=True)
            self.snapshot_dir = self.snapshot_dir.resolve(strict=True)
        except OSError as exc:
            raise DatasetStoreError(f"Could not initialize dataset storage: {exc}") from exc

        if not self._is_contained(self.snapshot_dir, self.storage_dir):
            raise DatasetStoreError("Snapshot directory must remain inside the storage root")

        self.database_path = self.storage_dir / "datasets.sqlite3"
        if self.database_path.is_symlink():
            raise DatasetStoreError("Dataset database path must not be a symbolic link")
        self._initialize()

    @staticmethod
    def _is_contained(path: Path, root: Path) -> bool:
        try:
            path.resolve(strict=False).relative_to(root.resolve(strict=True))
        except (OSError, ValueError):
            return False
        return True

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            connection = sqlite3.connect(self.database_path, timeout=30.0)
        except sqlite3.Error as exc:
            raise DatasetStoreError(f"Could not open dataset database: {exc}") from exc
        try:
            yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS dataset_snapshots (
                        dataset_id TEXT PRIMARY KEY COLLATE BINARY,
                        name TEXT NOT NULL,
                        format TEXT NOT NULL,
                        snapshot_path TEXT NOT NULL,
                        size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
                        content_sha256 TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                connection.commit()
        except sqlite3.Error as exc:
            raise DatasetStoreError(f"Could not initialize dataset database: {exc}") from exc

    def _validate_dataset_id(self, dataset_id: str) -> None:
        if not _DATASET_ID_PATTERN.fullmatch(dataset_id):
            raise DatasetStoreError(
                "dataset_id must contain 1 to 128 ASCII letters, digits, underscores, or hyphens"
            )

    def _snapshot_path(self, dataset_id: str) -> Path:
        self._validate_dataset_id(dataset_id)
        disk_key = hashlib.sha256(dataset_id.encode("utf-8")).hexdigest()
        path = self.snapshot_dir / f"dataset-{disk_key}.csv"
        if not self._is_contained(path, self.snapshot_dir):
            raise DatasetStoreError("Snapshot path must remain inside the snapshot directory")
        return path

    def _stage_source(self, source_path: Path) -> tuple[Path, str, int]:
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=".capture-",
                suffix=".tmp",
                dir=self.snapshot_dir,
                delete=False,
            ) as staged_file:
                staged_path = Path(staged_file.name)
        except OSError as exc:
            raise DatasetStoreError(
                f"Could not create a temporary dataset snapshot: {exc}"
            ) from exc

        try:
            try:
                content_sha256, size_bytes = capture_csv_snapshot(source_path, staged_path)
            except CsvIngestionError as exc:
                raise DatasetSourceError(str(exc)) from exc
            try:
                with staged_path.open("r+b") as staged_file:
                    os.fsync(staged_file.fileno())
            except OSError as exc:
                raise DatasetStoreError(f"Could not flush staged dataset snapshot: {exc}") from exc
            return staged_path, content_sha256, size_bytes
        except BaseException:
            staged_path.unlink(missing_ok=True)
            raise

    def add_csv(
        self,
        source_path: str | Path,
        *,
        dataset_id: str | None = None,
        name: str | None = None,
    ) -> DatasetMetadata:
        """Capture a CSV source and atomically register its immutable snapshot."""
        source = Path(source_path).expanduser()
        try:
            if not source.is_file():
                raise DatasetSourceError(f"CSV source is not a regular file: {source}")
        except OSError as exc:
            raise DatasetSourceError(f"Could not inspect CSV source {source}: {exc}") from exc

        resolved_id = dataset_id if dataset_id is not None else uuid.uuid4().hex
        self._validate_dataset_id(resolved_id)
        dataset_name = source.name if name is None else name
        if not dataset_name:
            raise DatasetStoreError("Dataset name must not be empty")

        staged_path, content_sha256, size_bytes = self._stage_source(source)
        snapshot_path = self._snapshot_path(resolved_id)
        created_at = datetime.now(UTC)
        metadata = DatasetMetadata(
            dataset_id=resolved_id,
            name=dataset_name,
            format=DatasetFormat.CSV,
            snapshot_path=str(snapshot_path),
            size_bytes=size_bytes,
            content_sha256=content_sha256,
            created_at=created_at,
        )
        published = False
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                existing = connection.execute(
                    "SELECT 1 FROM dataset_snapshots WHERE dataset_id = ?",
                    (resolved_id,),
                ).fetchone()
                if existing is not None:
                    raise DuplicateDatasetIdError(
                        f"Dataset ID {resolved_id!r} already exists"
                    )
                if snapshot_path.exists() or snapshot_path.is_symlink():
                    raise DatasetStoreError(
                        "A snapshot file exists without matching dataset metadata"
                    )
                os.replace(staged_path, snapshot_path)
                published = True
                try:
                    connection.execute(
                        "INSERT INTO dataset_snapshots "
                        "(dataset_id, name, format, snapshot_path, size_bytes, "
                        "content_sha256, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            metadata.dataset_id,
                            metadata.name,
                            metadata.format.value,
                            metadata.snapshot_path,
                            metadata.size_bytes,
                            metadata.content_sha256,
                            metadata.created_at.isoformat(),
                        ),
                    )
                    connection.commit()
                except sqlite3.IntegrityError as exc:
                    connection.rollback()
                    raise DuplicateDatasetIdError(
                        f"Dataset ID {resolved_id!r} already exists"
                    ) from exc
                except sqlite3.Error:
                    connection.rollback()
                    raise
        except DuplicateDatasetIdError:
            if published:
                snapshot_path.unlink(missing_ok=True)
            raise
        except (sqlite3.Error, OSError) as exc:
            if published:
                snapshot_path.unlink(missing_ok=True)
            raise DatasetStoreError(
                f"Could not save dataset snapshot {resolved_id!r}: {exc}"
            ) from exc
        finally:
            staged_path.unlink(missing_ok=True)
        return metadata

    def _metadata_from_row(self, row: tuple[object, ...]) -> DatasetMetadata:
        dataset_id, name, format_value, stored_path, size_bytes, digest, created_at = row
        try:
            expected_path = self._snapshot_path(str(dataset_id))
            recorded_path = Path(str(stored_path))
            if not self._is_contained(recorded_path, self.snapshot_dir):
                raise DatasetStoreError("Recorded snapshot path is outside the snapshot directory")
            if recorded_path.resolve(strict=False) != expected_path.resolve(strict=False):
                raise DatasetStoreError("Recorded snapshot path does not match its dataset ID")
            if not expected_path.is_file():
                raise DatasetStoreError(f"Snapshot file for dataset {dataset_id!r} is missing")
            return DatasetMetadata(
                dataset_id=str(dataset_id),
                name=str(name),
                format=DatasetFormat(str(format_value)),
                snapshot_path=str(expected_path),
                size_bytes=int(size_bytes),
                content_sha256=str(digest),
                created_at=datetime.fromisoformat(str(created_at)),
            )
        except DatasetStoreError:
            raise
        except (OSError, TypeError, ValueError) as exc:
            raise DatasetStoreError(f"Stored metadata for dataset {row[0]!r} is invalid") from exc

    def get(self, dataset_id: str) -> DatasetMetadata:
        """Return metadata for an exact, case-sensitive dataset ID."""
        self._validate_dataset_id(dataset_id)
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT dataset_id, name, format, snapshot_path, size_bytes, "
                    "content_sha256, created_at FROM dataset_snapshots "
                    "WHERE dataset_id = ? COLLATE BINARY",
                    (dataset_id,),
                ).fetchone()
        except sqlite3.Error as exc:
            raise DatasetStoreError(f"Could not retrieve dataset {dataset_id!r}: {exc}") from exc
        if row is None:
            raise DatasetNotFoundError(f"Dataset ID {dataset_id!r} was not found")
        return self._metadata_from_row(row)

    def list(self) -> tuple[DatasetMetadata, ...]:
        """Return all stored datasets in deterministic creation and ID order."""
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT dataset_id, name, format, snapshot_path, size_bytes, "
                    "content_sha256, created_at FROM dataset_snapshots "
                    "ORDER BY created_at COLLATE BINARY, dataset_id COLLATE BINARY"
                ).fetchall()
        except sqlite3.Error as exc:
            raise DatasetStoreError(f"Could not list datasets: {exc}") from exc
        return tuple(self._metadata_from_row(row) for row in rows)

    def delete(self, dataset_id: str) -> None:
        """Atomically remove a dataset's metadata and stored snapshot."""
        self._validate_dataset_id(dataset_id)
        snapshot_path = self._snapshot_path(dataset_id)
        tombstone_path = self.snapshot_dir / f".delete-{uuid.uuid4().hex}.tmp"
        moved_to_tombstone = False
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT snapshot_path FROM dataset_snapshots "
                    "WHERE dataset_id = ? COLLATE BINARY",
                    (dataset_id,),
                ).fetchone()
                if row is None:
                    raise DatasetNotFoundError(f"Dataset ID {dataset_id!r} was not found")
                stored_path = Path(str(row[0]))
                if not self._is_contained(stored_path, self.snapshot_dir):
                    raise DatasetStoreError(
                        "Recorded snapshot path is outside the snapshot directory"
                    )
                if stored_path.resolve(strict=False) != snapshot_path.resolve(strict=False):
                    raise DatasetStoreError("Recorded snapshot path does not match its dataset ID")
                if snapshot_path.exists() or snapshot_path.is_symlink():
                    os.replace(snapshot_path, tombstone_path)
                    moved_to_tombstone = True
                connection.execute(
                    "DELETE FROM dataset_snapshots WHERE dataset_id = ? COLLATE BINARY",
                    (dataset_id,),
                )
                connection.commit()
        except DatasetNotFoundError:
            raise
        except (sqlite3.Error, OSError) as exc:
            if moved_to_tombstone and tombstone_path.exists():
                try:
                    os.replace(tombstone_path, snapshot_path)
                except OSError as restore_exc:
                    raise DatasetStoreError(
                        f"Could not restore dataset snapshot after failed deletion: {restore_exc}"
                    ) from exc
            raise DatasetStoreError(f"Could not delete dataset {dataset_id!r}: {exc}") from exc
        if moved_to_tombstone:
            try:
                tombstone_path.unlink()
            except OSError as exc:
                raise DatasetStoreError(
                    f"Dataset metadata was deleted but snapshot cleanup failed: {exc}"
                ) from exc

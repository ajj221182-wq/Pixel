import os

from pixel.config import Config
from pixel.storage.base import StorageBackend


def create_database(config: Config) -> StorageBackend:
    """Instantiate the storage backend selected by config.storage_backend."""
    backend = config.storage_backend

    if backend == "cosmos":
        from pixel.storage.cosmos_database import CosmosDatabase

        endpoint = config.cosmos_endpoint or os.environ.get("PIXEL_COSMOS_ENDPOINT", "")
        key = config.cosmos_key or os.environ.get("PIXEL_COSMOS_KEY", "")
        if not endpoint or not key:
            raise RuntimeError(
                "storage_backend = 'cosmos' requires a Cosmos DB endpoint and key. Set "
                "cosmos_endpoint/cosmos_key in pixel.toml, or the PIXEL_COSMOS_ENDPOINT / "
                "PIXEL_COSMOS_KEY environment variables (recommended, keeps the key out of the config file)."
            )
        return CosmosDatabase(endpoint, key, config.cosmos_database_name)

    if backend == "sqlite":
        from pixel.storage.database import Database

        return Database(config.db_path)

    raise RuntimeError(f"Unknown storage_backend: {backend!r} (expected 'sqlite' or 'cosmos')")

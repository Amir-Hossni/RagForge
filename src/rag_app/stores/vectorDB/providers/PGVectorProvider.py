from typing import List 
import logging
from sqlalchemy.sql import text as sql_text
from sqlalchemy.sql import  quoted_name
import json
import math

from rag_app.models import RetrievedDocument
from ..VectorDBInterFace import VectorDBInterFace
from ..VectorDBEnums import  PgVectorTableSchemeEnums, PgVectorIndexTypeEnums, PgVectorDistanceMetricEnums, PgVectorStorageType


class PGVectorProvider(VectorDBInterFace):

    def __init__(self, db_client, default_vector_size: int = 1024,
        distance_method: str | None = None,
        storage_type: str | None = None,
        index_threshold: int = 100,):

        if default_vector_size <= 0:
            raise ValueError("default_vector_size must be positive")

        if index_threshold <= 0:
            raise ValueError("index_threshold must be positive")

        # Distance method validation
        valid_distance_methods = {item.value for item in PgVectorDistanceMetricEnums}
        distance_aliases = {
            "cosine": PgVectorDistanceMetricEnums.COSINE.value,
            "l2": PgVectorDistanceMetricEnums.L2.value,
            "ip": PgVectorDistanceMetricEnums.INNER_PRODUCT.value,
            "inner_product": PgVectorDistanceMetricEnums.INNER_PRODUCT.value,
            "l1": PgVectorDistanceMetricEnums.L1.value,
            "dot": PgVectorDistanceMetricEnums.L1.value,
        }

        if distance_method is None:
            distance_method = PgVectorDistanceMetricEnums.COSINE.value
        else:
            normalized_distance = str(distance_method).strip().lower()
            distance_method = distance_aliases.get(normalized_distance, distance_method)

        if distance_method not in valid_distance_methods:
            raise ValueError(f"Unsupported distance method: {distance_method}")

        # Storage type validation
        valid_storage_types = {PgVectorStorageType.VECTOR.value, PgVectorStorageType.HALFVEC.value}

        if storage_type is None:
            storage_type = PgVectorStorageType.VECTOR.value

        elif storage_type not in valid_storage_types:
            raise ValueError(f"Unsupported storage type: {storage_type}")

        self.db_client = db_client
        self.default_vector_size = default_vector_size
        self.index_threshold = index_threshold

        self.distance_method = distance_method
        self.storage_type = storage_type

        self.pgvector_table_prefix = PgVectorTableSchemeEnums.PREFIX.value

        self.logger = logging.getLogger("uvicorn")

        self.default_index_name = (lambda collection_name: f"{collection_name}_vector_idx")

    async def connect(self):
        async with self.db_client() as session:
            async with session.begin():
                await session.execute(sql_text(
                    "CREATE EXTENSION IF NOT EXISTS vector"
                ))
       

    async def disconnect(self):
        pass


    def _normalize_collection_name(self, collection_name: str) -> str:
        if not collection_name or not str(collection_name).strip():
            raise ValueError("Collection name cannot be empty")
        collection_name = str(collection_name).strip()
        if collection_name.startswith(self.pgvector_table_prefix):
            return collection_name
        return f"{self.pgvector_table_prefix}_{collection_name}"

    def _validate_collection_name(self, collection_name: str) -> None:
        if not collection_name.startswith(self.pgvector_table_prefix):
            raise ValueError(
                f"Collection name must start with '{self.pgvector_table_prefix}'"
            )    
                        
    async def _ensure_collection_exists(self, collection_name: str) -> bool:
        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)
        exists = await self.is_collection_exists(collection_name)
        if not exists:
            raise ValueError(f"Collection does not exist: {collection_name}")
        return True       
                 
    def _validate_vector(self, vector: list[float]) -> None:

        if not isinstance(vector, (list, tuple)):
            raise TypeError("Vector must be a list or tuple")

        if not vector:
            raise ValueError("Vector cannot be empty")

        if not all(
            isinstance(value, (int, float))
            and math.isfinite(value)
            for value in vector
        ):
            raise ValueError("Vector must contain only finite numeric values")      
        
        
    def _validate_metadata(self, metadata: dict | None) -> None:
        if metadata is not None and not isinstance(metadata, dict):
            raise TypeError("Metadata must be a dictionary or None") 
        
    def _get_distance_config(self) -> tuple[str, str]:

        distance_mapping = {
            PgVectorDistanceMetricEnums.COSINE.value: ("cosine", "<=>",),
            PgVectorDistanceMetricEnums.L2.value: ( "l2","<->",),
            PgVectorDistanceMetricEnums.INNER_PRODUCT.value: ("ip", "<#>",),
            PgVectorDistanceMetricEnums.L1.value: ("l1", "<+>",),
        }

        if self.distance_method not in distance_mapping:
            raise ValueError(f"Unsupported distance method: {self.distance_method}")

        suffix, operator = distance_mapping[self.distance_method]

        if self.storage_type == PgVectorStorageType.VECTOR.value:
            opclass = f"vector_{suffix}_ops"

        elif self.storage_type == PgVectorStorageType.HALFVEC.value:
            opclass = f"halfvec_{suffix}_ops"

        else:
            raise ValueError(f"Unsupported storage type: {self.storage_type}")

        return opclass, operator    
            
                  
    async def is_collection_exists(self, collection_name: str) -> bool:
        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)
        
        query = sql_text("""
                        SELECT EXISTS (
                            SELECT 1
                            FROM pg_tables
                            WHERE schemaname = current_schema()
                            AND tablename = :collection_name
                        )
                    """)
        async with self.db_client() as session:
            result = await session.execute(query, {"collection_name": collection_name})

            return result.scalar_one()
        
    
    async def list_all_collections(self) -> List[str]:
        query = sql_text("""       
                        SELECT tablename
                        FROM pg_tables
                        WHERE schemaname = current_schema()
                        AND tablename LIKE :prefix
                        ORDER BY tablename
                    """)
        async with self.db_client() as session:
            result = await session.execute(
                query,
                {"prefix": f"{self.pgvector_table_prefix}%"}
            )
            return result.scalars().all()
    
    
    async def get_collection_info(self, collection_name: str) -> dict | None:
        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)
        
        
        table_info_sql = sql_text("""        
                                SELECT schemaname, tablename, tableowner, tablespace, hasindexes
                                FROM pg_tables
                                WHERE schemaname = current_schema()
                                AND tablename = :collection_name
                            """)

        async with self.db_client() as session:

            table_info = await session.execute(table_info_sql, {"collection_name": collection_name})
            table_data = table_info.fetchone()

            if table_data is None:
                return None

            preparer = session.get_bind().dialect.identifier_preparer
            safe_table_name = preparer.quote(collection_name)
            count_sql = sql_text(f"SELECT COUNT(*) FROM {safe_table_name}")

            record_count = await session.execute(count_sql)

            return {
                "table_info": {
                    "schemaname": table_data.schemaname,
                    "tablename": table_data.tablename,
                    "tableowner": table_data.tableowner,
                    "tablespace": table_data.tablespace,
                    "hasindexes": table_data.hasindexes,
                },
                "record_count": record_count.scalar_one(),
            }
              
                
                
    async def delete_collection(self, collection_name: str) -> bool:
        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)

        async with self.db_client() as session:
            async with session.begin():
                preparer = session.get_bind().dialect.identifier_preparer
                safe_table_name = preparer.quote(collection_name)

                self.logger.info(f"Deleting collection: {collection_name}")
                
                delete_sql = sql_text(f"DROP TABLE IF EXISTS {safe_table_name}")
                await session.execute(delete_sql)

        return True

    async def delete_by_chunk_ids(self, collection_name: str, chunk_ids: list[int]) -> bool:
        if not chunk_ids:
            return True

        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)

        if not await self.is_collection_exists(collection_name):
            return True

        async with self.db_client() as session:
            async with session.begin():
                preparer = session.get_bind().dialect.identifier_preparer
                safe_collection_name = preparer.quote(collection_name)
                delete_sql = sql_text(
                    f"DELETE FROM {safe_collection_name} "
                    f"WHERE {PgVectorTableSchemeEnums.CHUNK_ID.value} = ANY(:chunk_ids)"
                )
                await session.execute(delete_sql, {"chunk_ids": list(chunk_ids)})

        return True

    async def create_collection(self, collection_name: str, embedding_size: int, do_reset: bool = False):
        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)
        
        storage_type = self.storage_type  

        if embedding_size <= 0:
            raise ValueError("embedding_size must be positive")   
        
        if self.storage_type == PgVectorStorageType.VECTOR.value:
            if embedding_size > 16000:
                raise ValueError("Vector dimensions cannot exceed 16000")

        elif self.storage_type == PgVectorStorageType.HALFVEC.value:
            if embedding_size > 16000:
                raise ValueError("Halfvec dimensions cannot exceed 16000")
        
        if do_reset:
            await self.delete_collection(collection_name=collection_name)
        
        collection_exists = await self.is_collection_exists(collection_name=collection_name)
        if collection_exists:
            return False

        self.logger.info(f"Creating collection: {collection_name}")

        async with self.db_client() as session:
            async with session.begin():
                preparer = session.get_bind().dialect.identifier_preparer
                safe_collection_name = preparer.quote(collection_name)

                create_sql = sql_text(
                    f'CREATE TABLE {safe_collection_name} ('
                    f'{PgVectorTableSchemeEnums.ID.value} bigserial PRIMARY KEY,'
                    f'{PgVectorTableSchemeEnums.TEXT.value} text, '
                    f'{PgVectorTableSchemeEnums.VECTOR.value} {storage_type}({embedding_size}), '
                    f'{PgVectorTableSchemeEnums.METADATA.value} jsonb DEFAULT \'{{}}\', '
                    f'{PgVectorTableSchemeEnums.CHUNK_ID.value} integer, '
                    f'FOREIGN KEY ({PgVectorTableSchemeEnums.CHUNK_ID.value}) '
                    f'REFERENCES chunks(chunk_id)'
                    ')'
                )

                await session.execute(create_sql)

        return True
    
    
    async def is_index_existed(self, collection_name: str) -> bool:
        
        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)
        index_name = self.default_index_name(collection_name)
        check_sql = sql_text("""
                            SELECT EXISTS (
                                SELECT 1
                                FROM pg_indexes
                                WHERE schemaname = current_schema()
                                AND tablename = :collection_name
                                AND indexname = :index_name
                            )
                        """)

        async with self.db_client() as session:
            result = await session.execute(
                check_sql,
                {
                    "collection_name": collection_name,
                    "index_name": index_name
                }
            )

            return result.scalar_one()
            
    async def create_vector_index(self, collection_name: str, index_type: str = PgVectorIndexTypeEnums.HNSW.value) -> bool:

        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)

        valid_index_types = {item.value for item in PgVectorIndexTypeEnums}

        if index_type not in valid_index_types:
            raise ValueError(f"Unsupported index type: {index_type}")

        opclass, _ = self._get_distance_config()

        await self._ensure_collection_exists(collection_name)

        index_name = self.default_index_name(collection_name)

        lock_key = f"pgvector_index:{collection_name}"

        async with self.db_client() as session:
            async with session.begin():
                # Acquire transaction-level advisory lock
                await session.execute(
                    sql_text(
                        "SELECT pg_advisory_xact_lock("
                        "hashtextextended(:lock_key, 0))"
                    ),
                    {"lock_key": lock_key}
                )

                # Re-check index existence AFTER acquiring lock
                check_sql = sql_text("""
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_indexes
                        WHERE schemaname = current_schema()
                        AND tablename = :collection_name
                        AND indexname = :index_name
                    )
                """)

                result = await session.execute(
                    check_sql,
                    {
                        "collection_name": collection_name,
                        "index_name": index_name
                    }
                )

                if result.scalar_one():
                    return False

                preparer = session.get_bind().dialect.identifier_preparer

                safe_collection_name = preparer.quote(collection_name)
                safe_index_name = preparer.quote(index_name)

                count_sql = sql_text(f"SELECT COUNT(*) FROM {safe_collection_name}")
                count_result = await session.execute(count_sql)
                records_count = count_result.scalar_one()

                if records_count < self.index_threshold:
                    return False

                self.logger.info(f"START: Creating vector index for {collection_name}")

                create_idx_sql = sql_text(
                    f"CREATE INDEX {safe_index_name} "
                    f"ON {safe_collection_name} "
                    f"USING {index_type} "
                    f"({PgVectorTableSchemeEnums.VECTOR.value} {opclass})"
                )

                await session.execute(create_idx_sql)

                self.logger.info(f"END: Created vector index for {collection_name}")

        return True
    

    async def reset_vector_index(self,collection_name: str,  
                                index_type: str = PgVectorIndexTypeEnums.HNSW.value) -> bool:

        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)
        await self._ensure_collection_exists(collection_name)
        index_name = self.default_index_name(collection_name)
        
        async with self.db_client() as session:
            async with session.begin():

                preparer = session.get_bind().dialect.identifier_preparer
                safe_index_name = preparer.quote(index_name)

                drop_sql = sql_text(f"DROP INDEX IF EXISTS {safe_index_name}")
                await session.execute(drop_sql)

        return await self.create_vector_index(collection_name=collection_name, index_type=index_type)


    
    async def insert_one(self, collection_name: str, text: str, vector: list, metadata: dict = None, record_id: int = None) -> bool:

        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)

        if not await self.is_collection_exists(collection_name=collection_name):
            self.logger.error(f"Can not insert new record to non-existed collection: {collection_name}")
            return False

        if record_id is None:
            self.logger.error(f"Can not insert new record without chunk_id: {collection_name}")
            return False

        async with self.db_client() as session:
            async with session.begin():

                preparer = session.get_bind().dialect.identifier_preparer
                safe_collection_name = preparer.quote(collection_name)

                insert_sql = sql_text(
                    f"INSERT INTO {safe_collection_name} "
                    f"({PgVectorTableSchemeEnums.TEXT.value}, "
                    f"{PgVectorTableSchemeEnums.VECTOR.value}, "
                    f"{PgVectorTableSchemeEnums.METADATA.value}, "
                    f"{PgVectorTableSchemeEnums.CHUNK_ID.value}) "
                    "VALUES (:text, :vector, :metadata, :chunk_id)"
                )

                metadata_json = (json.dumps(metadata, ensure_ascii=False)if metadata is not None else "{}")

                await session.execute(insert_sql, {
                    "text": text,
                    "vector": "[" + ",".join(str(v) for v in vector) + "]",
                    "metadata": metadata_json,
                    "chunk_id": record_id
                })

        await self.create_vector_index(collection_name=collection_name)

        return True

    

    async def insert_many(self, collection_name: str,
                        texts: list[str], vectors: list[list[float]],
                        metadata: list[dict | None] | None = None,
                        record_ids: list[int] | None = None,
                        batch_size: int = 50
                        ) -> bool:

        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)
        await self._ensure_collection_exists(collection_name)

        if batch_size <= 0:
            raise ValueError("batch_size must be positive")

        if record_ids is None:
            raise ValueError("record_ids cannot be None")

        if not (len(texts) == len(vectors) == len(record_ids)):
            raise ValueError("Texts, vectors and record_ids lengths must match")

        if metadata is None:
            metadata = [None] * len(texts)

        if len(metadata) != len(texts):
            raise ValueError("Metadata length must match texts length")

        for vector in vectors:
            self._validate_vector(vector)
            if len(vector) != self.default_vector_size:
                raise ValueError(f"Expected vector dimension {self.default_vector_size}, "f"got {len(vector)}")

        for item in metadata:
            self._validate_metadata(item)

        if not texts:
            return True

        async with self.db_client() as session:
            async with session.begin():
                preparer = session.get_bind().dialect.identifier_preparer
                safe_collection_name = preparer.quote(collection_name)
                batch_insert_sql = sql_text(
                    f"INSERT INTO {safe_collection_name} "
                    f"({PgVectorTableSchemeEnums.TEXT.value}, "
                    f"{PgVectorTableSchemeEnums.VECTOR.value}, "
                    f"{PgVectorTableSchemeEnums.METADATA.value}, "
                    f"{PgVectorTableSchemeEnums.CHUNK_ID.value}) "
                    "VALUES (:text, :vector, :metadata, :chunk_id)"
                )

                for i in range(0, len(texts), batch_size):

                    batch_texts = texts[i:i + batch_size]
                    batch_vectors = vectors[i:i + batch_size]
                    batch_metadata = metadata[i:i + batch_size]
                    batch_record_ids = record_ids[i:i + batch_size]

                    values = []

                    for (_text, _vector, _metadata, _record_id) in zip(
                        batch_texts, batch_vectors, batch_metadata, batch_record_ids):

                        metadata_json = json.dumps(
                            _metadata if _metadata is not None else {},
                            ensure_ascii=False
                        )

                        values.append({
                            "text": _text,
                            "vector": "[" + ",".join(
                                str(v) for v in _vector
                            ) + "]",
                            "metadata": metadata_json,
                            "chunk_id": _record_id
                        })

                    await session.execute(batch_insert_sql, values)

        await self.create_vector_index(collection_name=collection_name)

        return True
    
    
    
    async def search_by_vector(self, collection_name: str, vector: list[float], limit: int) -> list[RetrievedDocument]:

        collection_name = self._normalize_collection_name(collection_name)
        self._validate_collection_name(collection_name)
        await self._ensure_collection_exists(collection_name)

        if limit <= 0:
            raise ValueError("limit must be positive")

        self._validate_vector(vector)

        if len(vector) != self.default_vector_size:
            raise ValueError(
                f"Expected vector dimension {self.default_vector_size}, "
                f"got {len(vector)}"
            )

        _, search_operator = self._get_distance_config()

        vector_value = "[" + ",".join(str(v) for v in vector) + "]"

        score_expression = {
            "<=>": f"1 - ({PgVectorTableSchemeEnums.VECTOR.value} <=> :vector)",
            "<->": f"-({PgVectorTableSchemeEnums.VECTOR.value} <-> :vector)",
            "<#>": f"-({PgVectorTableSchemeEnums.VECTOR.value} <#> :vector)",
            "<+>": f"-({PgVectorTableSchemeEnums.VECTOR.value} <+> :vector)",
        }

        score_sql = score_expression[search_operator]

        async with self.db_client() as session:
            preparer = session.get_bind().dialect.identifier_preparer
            safe_collection_name = preparer.quote(collection_name)
            search_sql = sql_text(
                f"SELECT "
                f"{PgVectorTableSchemeEnums.TEXT.value} AS text, "
                f"{score_sql} AS score "
                f"FROM {safe_collection_name} "
                f"ORDER BY "
                f"{PgVectorTableSchemeEnums.VECTOR.value} "
                f"{search_operator} :vector "
                f"LIMIT :limit"
            )

            result = await session.execute(
                search_sql,
                {
                    "vector": vector_value,
                    "limit": limit
                }
            )

            records = result.fetchall()

            return [
                RetrievedDocument(
                    text=record.text,
                    score=record.score
                )
                for record in records
            ]
from .providers import QdrantDBProvider, PGVectorProvider
from .VectorDBEnums import VectorDBEnums   
from ...controllers.BaseController import BaseController 

from sqlalchemy.orm import sessionmaker
class VectorDBProviderFactory:
    
    def __init__(self, config: dict, db_client: sessionmaker | None = None):
        self.config = config
        self.base_controller = BaseController()
        self.db_client = db_client
        
    def create(self, provider: str):
        
        if provider == VectorDBEnums.QDRANT.value:
            qdrant_db_client = self.base_controller.get_db_path(db_name=self.config.VECTOR_DB_PATH)
            return QdrantDBProvider(
                db_client=qdrant_db_client,
                distance_metric=self.config.VECTOR_DB_DISTANCE_METRIC,      
                db_url=self.config.VECTOR_DB_URL,
                api_key=self.config.VECTOR_DB_API_KEY,
                timeout=self.config.VECTOR_DB_TIMEOUT,
                index_threshold=self.config.VECTOR_DB_PGVEC_INDEX_THRESHOLD if self.config.VECTOR_DB_PGVEC_INDEX_THRESHOLD is not None else 100,
          )
        
        if provider == VectorDBEnums.PGVECTOR.value:
            return PGVectorProvider(
                db_client=self.db_client,
                default_vector_size=self.config.EMBEDDING_MODEL_SIZE if self.config.EMBEDDING_MODEL_SIZE is not None else 1024,
                distance_method=self.config.VECTOR_DB_DISTANCE_METRIC,
                storage_type=self.config.VECTOR_DB_PGVEC_STORAGE_TYPE,
                index_threshold=self.config.VECTOR_DB_PGVEC_INDEX_THRESHOLD if self.config.VECTOR_DB_PGVEC_INDEX_THRESHOLD is not None else 100,
            )

        return None
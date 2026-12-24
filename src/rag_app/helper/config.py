from functools import lru_cache
from typing import Optional
from urllib.parse import quote_plus
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List
class Settings(BaseSettings):
    
    
    APP_NAME : str
    APP_VERSION : str

    FILE_ALLOWED_TYPES : list[str]
    FILE_MAX_SIZE : int
    FILE_DEFAULT_CHUNK_SIZE : int
    
    ### DATABASE CONFIG ####
    POSTGRES_USERNAME: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str
    POSTGRES_PORT: int
    POSTGRES_MAIN_DATABASE: str

    @property
    def POSTGRES_SYNC_URL(self) -> str:
        """Sync DB URL for Alembic migrations (psycopg v3 sync driver)."""
        return "postgresql+psycopg://{user}:{password}@{host}:{port}/{database}".format(
            user=quote_plus(self.POSTGRES_USERNAME),
            password=quote_plus(self.POSTGRES_PASSWORD),
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_MAIN_DATABASE,
        )

    @property
    def POSTGRES_ASYNC_URL(self) -> str:
        """Async DB URL for FastAPI / SQLAlchemy async engine (psycopg v3 async driver)."""
        return "postgresql+psycopg_async://{user}:{password}@{host}:{port}/{database}".format(
            user=quote_plus(self.POSTGRES_USERNAME),
            password=quote_plus(self.POSTGRES_PASSWORD),
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_MAIN_DATABASE,
        )
   
    
    #LLM PROVIDERS     
    GENERATION_BACKEND : Optional[str] = None
    EMBEDDING_BACKEND : Optional[str] = None

    OPENAI_API_KEY : Optional[str] = None
    OPENAI_API_URL : Optional[str] = None
    
    COHERE_API_KEY : Optional[str] = None
    
    ANTHROPIC_API_KEY : Optional[str] = None
    GOOGLE_API_KEY : Optional[str] = None
    
    NVIDIA_API_KEY : Optional[str] = None
    NVIDIA_API_URL : Optional[str] = None
    
    OLLAMA_API_URL : Optional[str] = None

    GENERATION_MODEL_ID_LITERAL : Optional[List[str]] = None

    GENERATION_MODEL_ID : Optional[str] = None
    EMBEDDING_MODEL_ID : Optional[str] = None
    EMBEDDING_MODEL_SIZE : Optional[int] = None


    GENERATION_DEFAULT_THINK: bool | str | dict | None = None
    
    INPUT_DEFAULT_MAX_CHARACTERS : Optional[int] = None
    GENERATION_DEFAULT_MAX_TOKENS : Optional[int] = None
    GENERATION_DEFAULT_TEMPERATURE : Optional[float] = None
    
    ### VECTOR DB PROVIDERS ###  
    VECTOR_DB_BACKEND_LITERAL : Optional[List[str]] = None

    VECTOR_DB_BACKEND : Optional[str] = None
    VECTOR_DB_PATH : Optional[str] = None
    VECTOR_DB_DISTANCE_METRIC : Optional[str] = None 
    VECTOR_DB_PGVEC_INDEX_THRESHOLD : Optional[int] = None 
    # when set, the client talks to a Qdrant server instead of the embedded local storage
    # the embedded mode allows only one process to open the storage folder at a time
    VECTOR_DB_URL : Optional[str] = None
    VECTOR_DB_API_KEY : Optional[str] = None
    VECTOR_DB_PGVEC_STORAGE_TYPE : Optional[str] = None
    VECTOR_DB_TIMEOUT : Optional[int] = 1000
    
    # URL LOADER
    URL_REQUEST_TIMEOUT : int = 15
    URL_MAX_REDIRECTS : int = 5
    
    # Templates Config
    PRIMARY_LANGUAGE : str = "en"
    DEFAULT_LANGUAGE : str = "en"
    
    
    # celery task queue config 
    CELERY_BROKER_URL: Optional[str] = None
    CELERY_RESULT_BACKEND: Optional[str] = None
    CELERY_TASK_SERIALIZER: Optional[str] = "json"
    CELERY_TASK_TIME_LIMIT: int = 600
    CELERY_TASK_ACKS_LATE: bool = False
    CELERY_WORKER_CONCURRENCY: Optional[int] = 2
    CELERY_FLOWER_PASSWORD: Optional[str] = None

    
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True)
        
        
@lru_cache
def get_settings():
    return  Settings()                          
# class Settings(BaseSettings):
#     model_config = SettingsConfigDict(env_file=".env")        
        
from enum import Enum


class VectorDBEnums(Enum):
    QDRANT = "QDRANT"
    PGVECTOR = "PGVECTOR"
    
    
class QdrantDistanceMetricEnums(Enum):
    COSINE = "cosine"
    DOT = "dot"     
    

class PgVectorTableSchemeEnums(Enum):
    ID = "id"
    TEXT = "text"
    VECTOR = "vector"
    CHUNK_ID = "chunk_id"
    METADATA = "metadata"
    PREFIX = "pgvector"

    
class PgVectorDistanceMetricEnums(Enum):
    COSINE = "vector_cosine_ops"
    L2 = "vector_l2_ops"
    INNER_PRODUCT = "vector_ip_ops"
    L1 = "vector_l1_ops"
    
class PgVectorIndexTypeEnums(Enum):
    HNSW = "hnsw"
    IVFFLAT = "ivfflat"      
        
        
        
class PgVectorStorageType(Enum):
    VECTOR = "vector"
    HALFVEC = "halfvec"
    SPARSEVEC = "sparsevec"
    BIT = "bit"        
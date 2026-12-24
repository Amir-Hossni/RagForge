import sys

from fastapi import APIRouter, status, Request
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from tqdm.auto import tqdm
import logging

from ..models import ResponseSignal
from ..models import ProjectModel, ChunkModel
from .schemes.nlp import PushRequest, SearchRequest
from ..controllers import NLPController
from ..tasks import index_data_content

logger = logging.getLogger("uvicorn.error")

nlp_router = APIRouter(
    prefix="/api/v1/nlp",
    tags=["api_v1", "nlp"]
)

PAGE_SIZE = 100


@nlp_router.post("/index/push/{project_id}" )
async def index_project(request: Request, project_id: int, push_request: PushRequest):
    
    task = index_data_content.delay(
        project_id=project_id,
        do_reset=push_request.do_reset                                      
    )
    
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "signal": ResponseSignal.DATA_PUSH_INDEXING_READY.value,
            "task_id": task.id
        })
    
    
    



@nlp_router.get("/index/info/{project_id}" )
async def get_project_index_info(request: Request, project_id: int):
    
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    project = await project_model.get_project_or_create(project_id=project_id)
        
    nlp_controller = NLPController(
        vectordb_client=request.app.vectordb_client,
        generation_client=request.app.generation_client,
        embedding_client=request.app.embedding_client,
        templateparser=request.app.templateparser
    )    
    
    collection_info = await nlp_controller.get_vector_db_collection_info(project=project)
    
    return JSONResponse(
        
        status_code=status.HTTP_200_OK,
        content=jsonable_encoder({
        "signal": ResponseSignal.VECTORDB_COLLECTION_RETRIVED.value,
        "collection_info": collection_info
        })
        )
    
    
    
    
@nlp_router.post("/index/search/{project_id}" )
async def search_index(request: Request, project_id: int, search_request: SearchRequest):    
    
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    project = await project_model.get_project_or_create(project_id=project_id)
            
    nlp_controller = NLPController(
        vectordb_client=request.app.vectordb_client,
        generation_client=request.app.generation_client,
        embedding_client=request.app.embedding_client,
        templateparser=request.app.templateparser
    )    
    
    results = await nlp_controller.search_vector_db_collection(
        project=project,
        text=search_request.text,
        limit=search_request.limit
    )
    
    if results is False:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "signal": ResponseSignal.VECTORDB_SEARCH_ERROR.value
                
            }
        )
        
    return JSONResponse(
            
            status_code=status.HTTP_200_OK,
            content=jsonable_encoder({
            "signal": ResponseSignal.VECTORDB_SEARCH_SUCCESS.value,
            "results": results
            })
            )
            
                
@nlp_router.post("/index/answer/{project_id}" )
async def asnwer_rag(request: Request, project_id: int, search_request: SearchRequest):    
    
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    project = await project_model.get_project_or_create(project_id=project_id)
            
    nlp_controller = NLPController(
        vectordb_client=request.app.vectordb_client,
        generation_client=request.app.generation_client,
        embedding_client=request.app.embedding_client,
        templateparser=request.app.templateparser
    )                    
    
    answer, full_prompt, chat_history = await nlp_controller.answer_rag_question(
        project=project,
        query=search_request.text,
        limit=search_request.limit
    )
    
    if not answer:
        return JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content={"signal": ResponseSignal.RAG_ANSWER_ERROR.value 
                }
            )
        
    return JSONResponse(content={
                    "signal": ResponseSignal.RAG_ANSWER_SUCCESS.value,
                    "answer": answer,
                    "full_prompt": full_prompt,
                    "chat_history": chat_history
                    
                      
                }
            )    

import sys

from fastapi import APIRouter, status, Request
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from tqdm.auto import tqdm
import logging

from ..models import ResponseSignal, Project, DataChunk
from ..models import ProjectModel, ChunkModel
from .schemes.nlp import PushRequest, SearchRequest
from ..controllers import NLPController


logger = logging.getLogger("uvicorn.error")

nlp_router = APIRouter(
    prefix="/api/v1/nlp",
    tags=["api_v1", "nlp"]
)

PAGE_SIZE = 100


@nlp_router.post("/index/push/{project_id}" )
async def index_project(request: Request, project_id: int, push_request: PushRequest):
    
    
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    chunk_model = await ChunkModel.create_instance(db_client=request.app.db_client)
    project = await project_model.get_project_or_create(project_id=project_id)
    
    
    if not project:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.PROJECT_NOT_FOUND.value
                
            }
        )


    nlp_controller = NLPController(
        vectordb_client=request.app.vectordb_client,
        generation_client=request.app.generation_client,
        embedding_client=request.app.embedding_client,
        templateparser=request.app.templateparser
    )

    has_records = True
    page_num = 1
    inserted_items_count = 0
    idx = 0

    #create collection name
    collection_name = nlp_controller.create_collection_name(project_id=project.project_id)
    
    _ = await request.app.vectordb_client.create_collection(
        collection_name=collection_name,
        embedding_size=request.app.embedding_client.embedding_size,
        do_reset=push_request.do_reset
    )
    
    # setup batching
    total_chunk_count = await chunk_model.get_total_chunks_count(project_id=project.project_id)
    
    pbar = tqdm(
        total=total_chunk_count,
        desc="vector indexing",
        position=0,
        leave=True,
        dynamic_ncols=True,
        file=sys.stdout
    )
    
    while has_records:
        page_chunks = await chunk_model.get_project_chunks(project_id=project.project_id, page_num=page_num)
        # if len(page_chunks):
        #     page_num += 1

        if not page_chunks or len(page_chunks) == 0:
            has_records = False
            break    

        chunks_ids = [c.chunk_id for c in page_chunks]
        idx += len(page_chunks)
        
        is_first_page = page_num == 1
        
        is_inserted = await nlp_controller.index_into_vector_db(
            project=project,
            chunks=page_chunks,
            # do_reset=push_request.do_reset and is_first_page,
            chunks_ids=chunks_ids
        )


        if not is_inserted:
                return JSONResponse(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        content={
                            "signal": ResponseSignal.INSERT_INTO_VECTORDB_ERROR.value

                        }
                    )

        pbar.update(len(page_chunks))
        inserted_items_count += len(page_chunks)    
        page_num += 1
        
    return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "signal": ResponseSignal.INSERT_INTO_VECTORDB_SUCCSESS.value,
                "inserted_items_count": inserted_items_count
            }
    )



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

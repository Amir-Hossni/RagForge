import sys

from ..celery_app import celery_app, get_setup_utils, project_advisory_lock
from ..helper import get_settings , Settings

from fastapi.concurrency import run_in_threadpool
import logging
import asyncio


from fastapi import APIRouter, status, Request
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from tqdm.auto import tqdm
import logging

from ..models import ResponseSignal
from ..models import ProjectModel, ChunkModel
from ..routes.schemes.nlp import PushRequest, SearchRequest
from ..controllers import NLPController

logger = logging.getLogger('celery_task')

@celery_app.task(
                 bind=True, name="tasks.data_indexing.index_data_content",
                 autoretry_for=(Exception,),
                 retry_kwargs={'max_retries': 3, 'countdown': 60}
                )
def index_data_content(self, project_id: int, do_reset: int):

    logger.warning("index_data_content started")
    return asyncio.run(_index_data_content(self, project_id, do_reset))



async def _index_data_content(task_instance, project_id: int, do_reset: int):
    db_engine = None
    vectordb_client = None


    try:
        (db_engine, db_client, llm_provider_factory, vectordb_provider_factory,
            generation_client, embedding_client, vectordb_client, templateparser) = await get_setup_utils()
        
        logger.info("index_data_content setup completed")
        
        async with project_advisory_lock(db_engine, project_id):
            project_model = await ProjectModel.create_instance(db_client=db_client)
            chunk_model = await ChunkModel.create_instance(db_client=db_client)
            project = await project_model.get_project_or_create(project_id=project_id)
            
            
            if not project:
                task_instance.update_state(
                    state='FAILURE',
                    meta={
                        'signal': ResponseSignal.NO_FILES_ERROR.value,
                    }
                )
                raise Exception(f"Project with ID {project_id} not found.")
        
            nlp_controller = NLPController(
                vectordb_client=vectordb_client,
                generation_client=generation_client,
                embedding_client=embedding_client,
                templateparser=templateparser
            )
        
            has_records = True
            page_num = 1
            inserted_items_count = 0
            idx = 0
        
            #create collection name
            collection_name = nlp_controller.create_collection_name(project_id=project.project_id)
            
            _ = await vectordb_client.create_collection(
                collection_name=collection_name,
                embedding_size=embedding_client.embedding_size,
                do_reset=do_reset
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
                        task_instance.update_state(
                            state='FAILURE',
                            meta={
                                'signal': ResponseSignal.INSERT_INTO_VECTORDB_ERROR.value
                            }
                        )
                        raise Exception(f"Failed to insert into vector database for project {project.project_id}.")
                            
        
                pbar.update(len(page_chunks))
                inserted_items_count += len(page_chunks)    
                page_num += 1
            
        task_instance.update_state(
            state="SUCCESS",
            meta={
                "signal": ResponseSignal.INSERT_INTO_VECTORDB_SUCCSESS.value,
            }
        )    
            
        return {
                    "signal": ResponseSignal.INSERT_INTO_VECTORDB_SUCCSESS.value,
                    "inserted_items_count": inserted_items_count
                }
        
    except Exception as e:
            logger.error(f"Task failed: {str(e)}")
            raise
    
    finally:
        if db_engine:
            try:
                await db_engine.dispose()
            except Exception as e:
                logger.error(f"Database cleanup failed: {str(e)}")

        if vectordb_client:
            try:
                await vectordb_client.disconnect()
            except Exception as e:
                logger.error(f"VectorDB cleanup failed: {str(e)}")    
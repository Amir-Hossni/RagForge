from fastapi import APIRouter, status, Request
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

import logging

from ..models import ResponseSignal, Project, DataChunk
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

    async with request.app.db_client() as session:
        result = await session.execute(select(Project).where(Project.project_id == project_id))
        project = result.scalar_one_or_none()
        if project is None:
            project = Project(project_id=project_id)
            session.add(project)
            await session.flush()
            await session.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('projects', 'project_id'), "
                    "COALESCE((SELECT MAX(project_id) FROM projects), 1), true)"
                )
            )
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                result = await session.execute(select(Project).where(Project.project_id == project_id))
                project = result.scalar_one_or_none()
                if project is None:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={"signal": ResponseSignal.PROJECT_ID_INVALID.value}
                    )
            else:
                await session.refresh(project)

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


        while has_records:
            offset = (page_num - 1) * PAGE_SIZE
            result = await session.execute(
                select(DataChunk)
                .where(DataChunk.chunk_project_id == project.project_id)
                .order_by(DataChunk.chunk_order)
                .offset(offset)
                .limit(PAGE_SIZE)
            )
            page_chunks = result.scalars().all()

            if not page_chunks or len(page_chunks) == 0:
                has_records = False
                break    

            chunks_ids = list(range(idx, idx + len(page_chunks)))
            idx += len(page_chunks)
          
            is_first_page = page_num == 1
          
            is_inserted = await nlp_controller.index_into_vector_db(
                project=project,
                chunks=page_chunks,
                do_reset=push_request.do_reset and is_first_page,
                chunks_ids=chunks_ids
            )


            if not is_inserted:
                    return JSONResponse(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            content={
                                "signal": ResponseSignal.INSERT_INTO_VECTORDB_ERROR.value

                            }
                        )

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

    async with request.app.db_client() as session:
        result = await session.execute(select(Project).where(Project.project_id == project_id))
        project = result.scalar_one_or_none()
        if project is None:
            project = Project(project_id=project_id)
            session.add(project)
            await session.flush()
            await session.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('projects', 'project_id'), "
                    "COALESCE((SELECT MAX(project_id) FROM projects), 1), true)"
                )
            )
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                result = await session.execute(select(Project).where(Project.project_id == project_id))
                project = result.scalar_one_or_none()
                if project is None:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={"signal": ResponseSignal.PROJECT_ID_INVALID.value}
                    )
            else:
                await session.refresh(project)

    nlp_controller = NLPController(
        vectordb_client=request.app.vectordb_client,
        generation_client=request.app.generation_client,
        embedding_client=request.app.embedding_client,
        templateparser=request.app.templateparser
    )    

    collection_info = nlp_controller.get_vector_db_collection_info(project=project)

    return JSONResponse(

        status_code=status.HTTP_200_OK,
        content=jsonable_encoder({
        "signal": ResponseSignal.VECTORDB_COLLECTION_RETRIVED.value,
        "collection_info": collection_info
        })
    )


@nlp_router.post("/index/search/{project_id}" )
async def search_index(request: Request, project_id: int, search_request: SearchRequest):

    async with request.app.db_client() as session:
        result = await session.execute(select(Project).where(Project.project_id == project_id))
        project = result.scalar_one_or_none()
        if project is None:
            project = Project(project_id=project_id)
            session.add(project)
            await session.flush()
            await session.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('projects', 'project_id'), "
                    "COALESCE((SELECT MAX(project_id) FROM projects), 1), true)"
                )
            )
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                result = await session.execute(select(Project).where(Project.project_id == project_id))
                project = result.scalar_one_or_none()
                if project is None:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={"signal": ResponseSignal.PROJECT_ID_INVALID.value}
                    )
            else:
                await session.refresh(project)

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
async def answer_rag(request: Request, project_id: int, search_request: SearchRequest):

    async with request.app.db_client() as session:
        result = await session.execute(select(Project).where(Project.project_id == project_id))
        project = result.scalar_one_or_none()
        if project is None:
            project = Project(project_id=project_id)
            session.add(project)
            await session.flush()
            await session.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('projects', 'project_id'), "
                    "COALESCE((SELECT MAX(project_id) FROM projects), 1), true)"
                )
            )
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                result = await session.execute(select(Project).where(Project.project_id == project_id))
                project = result.scalar_one_or_none()
                if project is None:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={"signal": ResponseSignal.PROJECT_ID_INVALID.value}
                    )
            else:
                await session.refresh(project)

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
                    content={"signal": ResponseSignal.RAG_ANSWER_ERROR.value }
                )

    return JSONResponse(content={
                    "signal": ResponseSignal.RAG_ANSWER_SUCCESS.value,
                    "answer": answer,
                    "full_prompt": full_prompt,
                    "chat_history": chat_history

                }
            )

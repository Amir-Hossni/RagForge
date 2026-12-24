from fastapi import  APIRouter , Depends, UploadFile , status , Request
from fastapi.responses import JSONResponse

import aiofiles
import logging
from pathlib import Path


from ..helper import get_settings , Settings
from ..controllers import DataController, ProcessController
from ..controllers.ProcessController import URLValidationError
from .schemes.data import ProcessRequest, URLRequest
from ..models import ResponseSignal,  Asset, AssetTypeEnum, ProjectModel, AssetModel
from ..tasks import process_project_files , process_and_push_workflow

logger = logging.getLogger('uvicorn_error')


data_router = APIRouter( 
    prefix="/api/v1/data",
    tags=["api_v1", "data"]
)


@data_router.post("/upload-data/{project_id}")
async def upload_data(request: Request, project_id: int, file: UploadFile,
                      app_settings: Settings = Depends(get_settings)
                    ):
    # project_id is an auto-increment integer primary key, always valid
    data_controller = DataController()
    
    #validate file properties
    is_valid , result_signal = data_controller.validate_uploaded_file(file=file)
    
    if not is_valid:
            return JSONResponse(
                status_code= status.HTTP_400_BAD_REQUEST,
                content={"signal" : result_signal
                }
            )
    
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    
    project = await project_model.get_project_or_create(project_id=project_id)
    

    file_path , file_id = data_controller.generate_unique_path(
        original_file_name=file.filename,
        project_id=project_id
        )
    
    try:
        async with aiofiles.open(file_path, "wb") as f:
            while chunk := await file.read(app_settings.FILE_DEFAULT_CHUNK_SIZE):
                await f.write(chunk)
    except Exception as e:
        logger.error(f"error while uploading file{e}")
        
        # remove the partially written file
        Path(file_path).unlink(missing_ok=True)
        
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal" : ResponseSignal.FILE_UPLOAD_FAILED.value
            }
        )       
    
    # store assest record in database       
    asset_model = await AssetModel.create_instance(db_client=request.app.db_client)
  
    asset_resource = Asset(
        asset_project_id= project.project_id,
        asset_type= AssetTypeEnum.FILE.value,
        asset_name= file_id,
        asset_size= Path(file_path).stat().st_size
    )
    
    asset_record = await asset_model.create_asset(asset=asset_resource)
    
    return JSONResponse(
                    content={
                        "signal" : ResponseSignal.FILE_UPLOAD_SUCCESS.value,
                        "file_id" : str(asset_record.asset_id)
                    }
                )        
            
            
            
@data_router.post("/upload-url/{project_id}")
async def upload_url(request: Request, project_id: int, url_request: URLRequest):
    # project_id is an auto-increment integer primary key, always valid
    url = str(url_request.url)
    
    try:
        await ProcessController.validate_public_url(url)
    except URLValidationError as e:
        logger.error(f"url not allowed: {url} - {e}")
        
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.URL_NOT_ALLOWED.value
            }
        )
    
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    
    project = await project_model.get_project_or_create(project_id=project_id)
    
    asset_model = await AssetModel.create_instance(db_client=request.app.db_client)
    
    # (asset_name, asset_project_id) is a unique index
    asset_record = await asset_model.get_asset_record(asset_project_id=project.project_id, asset_name=url)
    
    if asset_record is not None:
        return JSONResponse(
            content={
                "signal": ResponseSignal.URL_ALREADY_EXISTS.value,
                "file_id": str(asset_record.asset_id)
            }
        )
    
    asset_resource = Asset(
        asset_project_id= project.project_id,
        asset_type= AssetTypeEnum.URL.value,
        asset_name= url,
        asset_size= 0
    )
    
    asset_record = await asset_model.create_asset(asset=asset_resource)
    
    return JSONResponse(
        content={
            "signal": ResponseSignal.URL_ADDED_SUCCESS.value,
            "file_id": str(asset_record.asset_id)
        }
    )
    
    

@data_router.post("/process/{project_id}")  
async def process_endpoint(request: Request, project_id: int, process_request: ProcessRequest):    
    
    
    
    chunk_size= process_request.chunk_size
    overlap_size= process_request.overlap_size
    do_reset= process_request.do_reset
    
    task = process_project_files.delay(
        project_id=project_id,
        file_id=process_request.file_id,
        chunk_size=chunk_size,
        overlap_size=overlap_size,
        do_reset=do_reset
        )
    
    return JSONResponse(
            content={
                        "signal": ResponseSignal.PROCESSING_SUCCESS.value,
                        "task_id": task.id,
                        
                    }   
        )
    
   
   
@data_router.post("/process-and-push/{project_id}")  
async def process_and_push_endpoint(request: Request, project_id: int, process_request: ProcessRequest):    
    
    
    
    chunk_size= process_request.chunk_size
    overlap_size= process_request.overlap_size
    do_reset= process_request.do_reset
    
    workflow_task = process_and_push_workflow.delay(
        project_id=project_id,
        file_id=process_request.file_id,
        chunk_size=chunk_size,
        overlap_size=overlap_size,
        do_reset=do_reset,
    )
    
    return JSONResponse(
        content={
            "signal": ResponseSignal.PROCESS_AND_PUSH_WORKFLOW_READY.value,
            "workflow_task_id": workflow_task.id
        }
    )
   
                                                        
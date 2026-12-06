from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from fastapi import FastAPI, Response, Request
from starlette.middleware.base import BaseHTTPMiddleware
import time

REQUEST_COUNT = Counter("http_requests_total", "Total HTTP requests", ["method", "endpoint", "http_status"])
REQUEST_LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency in seconds", ["method", "endpoint"])


class MetricsMiddleware(BaseHTTPMiddleware):
    
    async def dispatch(self, request: Request, call_next):
        
        start_time = time.perf_counter()
        response = None
        
        try:
            response = await call_next(request)
            return response

        finally:
            duration = time.perf_counter() - start_time
            
            route = request.scope.get("route")
            endpoint = route.path if route else "unmatched"
            
            status_code = response.status_code if response else 500
        
            REQUEST_COUNT.labels(method=request.method, endpoint=endpoint, http_status=status_code).inc()
            REQUEST_LATENCY.labels(method=request.method, endpoint=endpoint).observe(duration)

        
    
    
def setup_metrics(app: FastAPI):  
    """Setup metrics middleware for the FastAPI app."""
    app.add_middleware(MetricsMiddleware)
    
    @app.get("/metrics_SS5gon1_11", include_in_schema=False)
    async def get_metrics():
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
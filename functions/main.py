from firebase_functions import https_fn
from fastapi import FastAPI, Form
from fastapi.openapi.utils import get_openapi
from fastapi.params import Form as FormParam
import json
import inspect
from typing import Callable, Any, Optional
import traceback
import os

# Configuração inicial
PROJECT_ID = "estudo-3fa08"
REGION = "us-central1"
FUNCTION_NAME = "api"
BASE_PATH = f"/{PROJECT_ID}/{REGION}/{FUNCTION_NAME}"

# FastAPI (usado apenas para documentação)
app = FastAPI(
    title="API no Firebase",
    description="Documentação automática",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    openapi_version="3.0.0"
)

# ================= DECORADOR DE ROTAS =================

def api_route(path: str, methods: list[str] = ["GET"]):
    def decorator(func: Callable):

        if "GET" in methods:
            app.get(path)(func)
        if "POST" in methods:
            app.post(path)(func)
        if "PUT" in methods:
            app.put(path)(func)
        if "DELETE" in methods:
            app.delete(path)(func)

        if not hasattr(app, "_manual_routes"):
            app._manual_routes = {}

        for method in methods:
            key = f"{method}:{path}"
            app._manual_routes[key] = func

        return func

    return decorator

# ================= ROTAS =================

@api_route("/", methods=["GET"])
def root():
    return {"message": "Hello World"}

@api_route("/items/{item_id}", methods=["GET"])
def get_item(item_id: int):
    return {"item_id": item_id, "name": "Item Teste"}

@api_route("/items/", methods=["POST"])
def create_item(data: dict):
    return {"id": 1, **data}

@api_route("/itemnovo", methods=["POST"])
def item_novo(nome: str = Form(..., description="Nome do item"), 
              descricao: str = Form(..., description="Descrição do item")):
    return {
        "id": 2,
        "nome": nome,
        "descricao": descricao
    }

@api_route("/health", methods=["GET"])
def health():
    return {"status": "ok"}

@api_route("/nova-rota", methods=["GET"])
def nova_rota_get():
    return {"message": "Esta é a nova rota GET"}

@api_route("/nova-rota", methods=["PUT"])
def nova_rota_put():
    return {"message": "Esta é a nova rota PUT"}

# ================= OPENAPI CUSTOM =================

def custom_openapi():

    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        openapi_version="3.0.0",
        description=app.description,
        routes=app.routes,
    )

    openapi_schema["servers"] = [
        {
            "url": BASE_PATH,
            "description": "Firebase Functions server"
        }
    ]

    app.openapi_schema = openapi_schema
    return app.openapi_schema

app.openapi = custom_openapi

# ================= SWAGGER HTML =================

SWAGGER_HTML = """
<!DOCTYPE html>
<html>
<head>
<title>{title}</title>
<meta charset="utf-8"/>
<link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@3/swagger-ui.css" />
<style>
body {{ margin:0 }}
.topbar {{ display:none }}
</style>
</head>
<body>
<div id="swagger-ui"></div>
<script src="https://unpkg.com/swagger-ui-dist@3/swagger-ui-bundle.js"></script>
<script>
SwaggerUIBundle({{
url: '{openapi_url}',
dom_id: '#swagger-ui'
}});
</script>
</body>
</html>
"""

# ================= FUNÇÕES AUXILIARES =================

def find_manual_route(method: str, path: str) -> Optional[Callable]:

    if not hasattr(app, "_manual_routes"):
        return None

    key = f"{method}:{path}"

    if key in app._manual_routes:
        return app._manual_routes[key]

    for route_key, func in app._manual_routes.items():

        route_method, route_path = route_key.split(":", 1)

        if route_method != method:
            continue

        if match_path_with_params(route_path, path):
            return func

    return None


def match_path_with_params(route_path: str, request_path: str):

    route_parts = route_path.split("/")
    request_parts = request_path.split("/")

    if len(route_parts) != len(request_parts):
        return False

    for rp, rq in zip(route_parts, request_parts):

        if rp.startswith("{") and rp.endswith("}"):
            continue

        if rp != rq:
            return False

    return True


def extract_path_params(route_path: str, request_path: str):

    params = {}

    route_parts = route_path.split("/")
    request_parts = request_path.split("/")

    for rp, rq in zip(route_parts, request_parts):

        if rp.startswith("{") and rp.endswith("}"):

            name = rp[1:-1]
            params[name] = rq

    return params


def execute_function(func: Callable, path_params: dict, query_params: dict, body: Any):

    sig = inspect.signature(func)
    kwargs = {}

    all_params = {**path_params, **query_params}

    if body and isinstance(body, dict):
        all_params.update(body)

    for param_name, param in sig.parameters.items():

        # suporte Form()
        if isinstance(param.default, FormParam):

            if body and param_name in body:
                kwargs[param_name] = body[param_name]

            continue

        if param_name in all_params:

            value = all_params[param_name]

            if param.annotation != inspect.Parameter.empty:

                try:

                    if param.annotation == int:
                        value = int(value)

                    elif param.annotation == float:
                        value = float(value)

                    elif param.annotation == bool:
                        value = str(value).lower() in ["true", "1", "yes"]

                except:
                    pass

            kwargs[param_name] = value

    return func(**kwargs)

# ================= FIREBASE FUNCTION =================

@https_fn.on_request()
def api(req: https_fn.Request) -> https_fn.Response:

    path = req.path
    method = req.method

    print(f"Request {method} {path}")

    try:

        if path == "/docs":

            openapi_url = f"{BASE_PATH}/openapi.json"

            html = SWAGGER_HTML.format(
                title=app.title,
                openapi_url=openapi_url
            )

            return https_fn.Response(
                html,
                status=200,
                headers={"Content-Type": "text/html"}
            )

        if path == "/openapi.json":

            return https_fn.Response(
                json.dumps(app.openapi(), indent=2),
                status=200,
                headers={"Content-Type": "application/json"}
            )

        func = find_manual_route(method, path)

        if func:

            route_path = None

            for key, f in app._manual_routes.items():

                if f == func:

                    route_path = key.split(":", 1)[1]
                    break

            path_params = extract_path_params(route_path, path) if route_path else {}
            query_params = dict(req.args) if req.args else {}

            body = None

            if method in ["POST", "PUT", "PATCH"]:

                content_type = req.headers.get("content-type", "")

                if "application/json" in content_type and req.data:

                    try:
                        body = json.loads(req.data)
                    except:
                        body = {}

                elif "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:

                    if req.form:
                        body = dict(req.form)

                elif req.data:

                    body = {"raw": req.data.decode("utf-8")}

            result = execute_function(func, path_params, query_params, body)

            return https_fn.Response(
                json.dumps(result, ensure_ascii=False),
                status=200,
                headers={"Content-Type": "application/json"}
            )

        return https_fn.Response(
            json.dumps({"error": "Rota nao encontrada"}),
            status=404,
            headers={"Content-Type": "application/json"}
        )

    except Exception as e:

        print(traceback.format_exc())

        return https_fn.Response(
            json.dumps({"error": str(e)}),
            status=500,
            headers={"Content-Type": "application/json"}
        )
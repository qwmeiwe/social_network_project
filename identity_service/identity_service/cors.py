from urllib.parse import urlsplit

from django.http import HttpResponse


class LocalFrontendCorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def is_frontend_origin(request, origin):
        if not origin:
            return False
        try:
            parsed_origin = urlsplit(origin)
            host = urlsplit(f"//{request.get_host()}")
            return (
                parsed_origin.scheme == "http"
                and parsed_origin.port == 5000
                and parsed_origin.hostname == host.hostname
            )
        except ValueError:
            return False

    def __call__(self, request):
        origin = request.headers.get("Origin")
        allowed_origin = self.is_frontend_origin(request, origin)
        if request.method == "OPTIONS" and allowed_origin:
            response = HttpResponse(status=204)
        else:
            response = self.get_response(request)
        if allowed_origin:
            response["Access-Control-Allow-Origin"] = origin
            response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            response["Access-Control-Max-Age"] = "600"
            response["Vary"] = "Origin"
        return response

from django.conf import settings


def local_not_found(get_response):
    # Django bypasses handler404 in DEBUG. Preserve slash redirects and non-HTML responses.
    def middleware(request):
        response = get_response(request)
        if (settings.DEBUG and response.status_code == 404
                and response.get('Content-Type', '').startswith('text/html')
                and not request.path.startswith(('/static/', '/media/'))):
            from .views import page_not_found
            return page_not_found(request)
        return response
    return middleware

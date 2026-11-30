from functools import wraps
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden

def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if request.user.role not in roles:
                return HttpResponseForbidden("You do not have permission to access this page.")
            return view(request, *args, **kwargs)
        return _wrapped_view
    return decorator
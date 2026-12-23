"""
URL configuration for back project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path,include
from django.conf.urls.static import static
from django.conf import settings
from rest_framework_simplejwt import views as jwt_views

urlpatterns = [
    # SECURITY (#17): /admin/doc/ (admindocs) removed — internal API
    # documentation must not be served in production.
    path('admin/', admin.site.urls),
    path("api/",include("case.urls")),
    path("api/",include("ioc.urls")),
    path("api/",include("artefact.urls")),
    path("api/",include("yaras.urls")),
    path("api/",include("source.urls")),
    path("api/",include("task.urls")),
    path("api/",include("user.urls")),
    path("api/",include("stix.urls")),
    path("api/",include("hayabusa.urls")),
    path("api/",include("capa.urls")),
    path("api/token/", jwt_views.TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", jwt_views.TokenRefreshView.as_view(), name="token_refresh"),
] + static(settings.STATIC_URL,document_root=settings.STATIC_ROOT)

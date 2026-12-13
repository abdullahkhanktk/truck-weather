from django.urls import path

from planner.views import configuration, trip

urlpatterns = [path("api/config/", configuration), path("api/trip/", trip)]

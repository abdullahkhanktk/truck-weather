from django.urls import path

from planner.views import trip

urlpatterns = [path("api/trip/", trip)]

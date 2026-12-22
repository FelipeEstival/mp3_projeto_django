from django.urls import path
from myapp import views

urlpatterns = [
    path('', views.home, name='home'),
    path('audio/<str:nome_arquivo>/', views.servir_audio, name='servir_audio'),
    path('download/<str:nome_arquivo>/', views.baixar_arquivo, name='baixar_arquivo'),
]

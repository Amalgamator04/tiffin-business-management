from django.contrib import admin
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from apps.core.views import CustomerViewSet, OrderViewSet, BillViewSet, PaymentViewSet, DashboardView, ReportView, ReportExportView, ReconciliationViewSet, StatementView, HealthView, RegisterView, InvoiceSettingsView, DailyOrdersWorkbookImportView
router=DefaultRouter()
router.register('customers',CustomerViewSet); router.register('orders',OrderViewSet); router.register('bills',BillViewSet); router.register('payments',PaymentViewSet); router.register('reconciliations',ReconciliationViewSet)
urlpatterns=[path('admin/',admin.site.urls),path('api/auth/register/',RegisterView.as_view()),path('api/auth/token/',TokenObtainPairView.as_view()),path('api/auth/refresh/',TokenRefreshView.as_view()),path('api/health/',HealthView.as_view()),path('api/dashboard/',DashboardView.as_view()),path('api/reports/export/',ReportExportView.as_view()),path('api/reports/',ReportView.as_view()),path('api/reports/summary/',ReportView.as_view()),path('api/invoice-settings/',InvoiceSettingsView.as_view()),path('api/imports/daily-orders/',DailyOrdersWorkbookImportView.as_view()),path('api/customers/<uuid:customer_id>/statement/',StatementView.as_view()),path('api/schema/',SpectacularAPIView.as_view()),path('api/docs/',SpectacularSwaggerView.as_view(url_name='schema')),path('api/',include(router.urls))]

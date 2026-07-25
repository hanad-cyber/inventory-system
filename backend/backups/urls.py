from django.urls import path

from backups.views import BackupDownloadView, BackupListCreateView, BackupPolicyView, BackupValidateView

urlpatterns = [
    path("backups", BackupListCreateView.as_view(), name="backups"),
    path("backups/policy", BackupPolicyView.as_view(), name="backup-policy"),
    path("backups/validate", BackupValidateView.as_view(), name="backup-validate"),
    path("backups/<uuid:backup_id>/download", BackupDownloadView.as_view(), name="backup-download"),
]

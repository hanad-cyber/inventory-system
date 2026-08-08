from django.urls import path

from backups.views import BackupCleanupView, BackupDownloadView, BackupFailedClearView, BackupListCreateView, BackupPolicyView, BackupValidateView, NightlyBackupView

urlpatterns = [
    path("backups", BackupListCreateView.as_view(), name="backups"),
    path("backups/policy", BackupPolicyView.as_view(), name="backup-policy"),
    path("backups/validate", BackupValidateView.as_view(), name="backup-validate"),
    path("backups/failed", BackupFailedClearView.as_view(), name="backup-failed-clear"),
    path("backups/nightly/", NightlyBackupView.as_view(), name="backup-nightly"),
    path("backups/cleanup/", BackupCleanupView.as_view(), name="backup-cleanup"),
    path("backups/<uuid:backup_id>/download", BackupDownloadView.as_view(), name="backup-download"),
]

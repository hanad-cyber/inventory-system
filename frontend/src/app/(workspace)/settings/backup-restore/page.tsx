"use client";

import { Badge, Button, Card, Skeleton, useToast } from "@/components/ui";
import { api, type BackupPolicy, type BackupRecord, type BackupValidationResult } from "@/lib/api";
import {
  AlertTriangle,
  ArchiveRestore,
  CalendarClock,
  CheckCircle2,
  Clock,
  Database,
  Download,
  FileArchive,
  HardDrive,
  Loader2,
  Lock,
  RefreshCcw,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

function formatBytes(value: number): string {
  if (!value) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  return `${(value / 1024 ** index).toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

function formatDate(value?: string | null): string {
  if (!value) return "Not available";
  return new Intl.DateTimeFormat("en", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

const restoreSteps = [
  "Validate manifest and checksum",
  "Create a fresh pre-restore backup",
  "Run restore in maintenance mode",
  "Verify stock, sales, users, and media",
  "Record the admin action in audit trail",
];

export default function BackupRestorePage() {
  const { addToast } = useToast();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [policy, setPolicy] = useState<BackupPolicy | null>(null);
  const [backups, setBackups] = useState<BackupRecord[]>([]);
  const [validation, setValidation] = useState<BackupValidationResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [validating, setValidating] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadBackups = useCallback(async () => {
    setError(null);
    const [policyResult, backupResult] = await Promise.all([api.backupPolicy(), api.backups()]);
    setPolicy(policyResult);
    setBackups(backupResult);
  }, []);

  useEffect(() => {
    loadBackups()
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load backup status."))
      .finally(() => setLoading(false));
  }, [loadBackups]);

  async function handleCreateBackup() {
    setCreating(true);
    try {
      const record = await api.createBackup({ backup_type: "manual" });
      setBackups((current) => [record, ...current.filter((item) => item.id !== record.id)]);
      setPolicy((current) => current ? { ...current, latest_backup_at: record.created_at, latest_backup_id: record.id } : current);
      addToast("success", "Backup created and checksum recorded.");
    } catch (err) {
      addToast("error", err instanceof Error ? err.message : "Backup failed.");
    } finally {
      setCreating(false);
    }
  }

  async function handleDownloadBackup(record: BackupRecord) {
    setDownloadingId(record.id);
    try {
      const result = await api.downloadBackup(record.id);
      downloadBlob(result.blob, result.filename || record.filename);
      addToast("success", "Backup download started.");
    } catch (err) {
      addToast("error", err instanceof Error ? err.message : "Download failed.");
    } finally {
      setDownloadingId(null);
    }
  }

  async function handleValidateFile(file: File) {
    setValidating(true);
    setValidation(null);
    try {
      const result = await api.validateBackup(file);
      setValidation(result);
      addToast("success", "Backup package is valid.");
    } catch (err) {
      addToast("error", err instanceof Error ? err.message : "Validation failed.");
    } finally {
      setValidating(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  }

  return (
    <div className="max-w-7xl space-y-5 pb-10">
      <section
        className="rounded-[var(--radius-lg)] border p-5"
        style={{ background: "var(--surface-card)", borderColor: "var(--border-default)" }}
      >
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="max-w-3xl">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <ArchiveRestore size={18} style={{ color: "var(--primary-600)" }} />
              <Badge variant="info">Admin only</Badge>
              <Badge variant={policy?.private_storage ? "success" : "warning"}>
                {policy?.private_storage ? "Private storage" : "Storage unknown"}
              </Badge>
              <Badge variant={policy?.restore_enabled ? "warning" : "default"}>
                {policy?.restore_enabled ? "Restore enabled" : "Restore locked"}
              </Badge>
            </div>
            <h2 className="text-xl font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
              Backup & Restore Control
            </h2>
            <p className="mt-2 max-w-2xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>
              Create protected backup packages, download them for off-site storage, and validate packages before any
              recovery work. Restore stays locked unless the backend is explicitly configured for maintenance mode.
            </p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row lg:flex-col">
            <Button
              variant="primary"
              icon={creating ? <Loader2 size={16} className="animate-spin" /> : <FileArchive size={16} />}
              loading={creating}
              disabled={loading || !policy?.create_enabled}
              onClick={handleCreateBackup}
            >
              Create Backup
            </Button>
            <Button
              variant="secondary"
              icon={validating ? <Loader2 size={16} className="animate-spin" /> : <Upload size={16} />}
              disabled={validating}
              onClick={() => fileInputRef.current?.click()}
            >
              Validate Package
            </Button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".zip,application/zip,application/x-zip-compressed"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) void handleValidateFile(file);
              }}
            />
          </div>
        </div>
      </section>

      {error && (
        <section
          className="rounded-[var(--radius-lg)] border p-4"
          style={{ background: "var(--danger-50)", borderColor: "var(--danger-200)" }}
        >
          <div className="flex items-start gap-3">
            <AlertTriangle size={18} className="mt-0.5 flex-shrink-0" style={{ color: "var(--danger-700)" }} />
            <div>
              <p className="text-sm font-bold" style={{ color: "var(--danger-800)" }}>
                Backup system could not be loaded
              </p>
              <p className="mt-1 text-sm" style={{ color: "var(--danger-700)" }}>
                {error}
              </p>
            </div>
          </div>
        </section>
      )}

      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Card className="!p-4">
          <Clock size={18} style={{ color: "var(--primary-600)" }} />
          <p className="mt-3 text-xs font-bold uppercase" style={{ color: "var(--text-tertiary)" }}>
            Latest Backup
          </p>
          <p className="mt-1 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            {loading ? <Skeleton className="h-4 w-32" /> : formatDate(policy?.latest_backup_at)}
          </p>
        </Card>
        <Card className="!p-4">
          <HardDrive size={18} style={{ color: "var(--info-600)" }} />
          <p className="mt-3 text-xs font-bold uppercase" style={{ color: "var(--text-tertiary)" }}>
            Stored Packages
          </p>
          <p className="mt-1 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            {loading ? <Skeleton className="h-4 w-20" /> : backups.length}
          </p>
        </Card>
        <Card className="!p-4">
          <CalendarClock size={18} style={{ color: "var(--success-600)" }} />
          <p className="mt-3 text-xs font-bold uppercase" style={{ color: "var(--text-tertiary)" }}>
            Retention
          </p>
          <p className="mt-1 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            {loading || !policy ? <Skeleton className="h-4 w-28" /> : `${policy.retention.daily}/${policy.retention.weekly}/${policy.retention.monthly}`}
          </p>
        </Card>
        <Card className="!p-4">
          <ShieldCheck size={18} style={{ color: "var(--warning-600)" }} />
          <p className="mt-3 text-xs font-bold uppercase" style={{ color: "var(--text-tertiary)" }}>
            Integrity
          </p>
          <p className="mt-1 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            Manifest + SHA-256
          </p>
        </Card>
      </section>

      <section className="grid gap-5 xl:grid-cols-[1.35fr_0.65fr]">
        <Card
          title="Backup Packages"
          subtitle="Download a copy after every successful backup and store it on a second device or cloud vault."
          action={
            <Button variant="ghost" size="sm" icon={<RefreshCcw size={15} />} onClick={() => void loadBackups()}>
              Refresh
            </Button>
          }
        >
          <div className="overflow-x-auto rounded-[var(--radius-md)] border" style={{ borderColor: "var(--border-default)" }}>
            <div className="min-w-[760px]">
              <div className="grid grid-cols-[1.2fr_0.7fr_0.7fr_0.9fr_auto] gap-3 border-b px-4 py-3 text-xs font-bold uppercase" style={{ borderColor: "var(--border-subtle)", color: "var(--text-tertiary)" }}>
                <span>File</span>
                <span>Status</span>
                <span>Size</span>
                <span>Created</span>
                <span className="text-right">Action</span>
              </div>
              {loading ? (
                <div className="space-y-3 p-4">
                  <Skeleton className="h-10 w-full" />
                  <Skeleton className="h-10 w-full" />
                  <Skeleton className="h-10 w-full" />
                </div>
              ) : backups.length ? (
                backups.map((record) => (
                  <div
                    key={record.id}
                    className="grid grid-cols-[1.2fr_0.7fr_0.7fr_0.9fr_auto] items-center gap-3 border-b px-4 py-3 last:border-b-0"
                    style={{ borderColor: "var(--border-subtle)" }}
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
                        {record.filename || "Backup in progress"}
                      </p>
                      <p className="truncate text-xs" style={{ color: "var(--text-tertiary)" }}>
                        {record.sha256 || record.id}
                      </p>
                    </div>
                    <Badge variant={record.status === "completed" ? "success" : record.status === "failed" ? "danger" : "warning"}>
                      {record.status}
                    </Badge>
                    <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                      {formatBytes(record.size_bytes)}
                    </span>
                    <span className="text-sm" style={{ color: "var(--text-secondary)" }}>
                      {formatDate(record.created_at)}
                    </span>
                    <Button
                      variant="secondary"
                      size="sm"
                      icon={<Download size={15} />}
                      loading={downloadingId === record.id}
                      disabled={record.status !== "completed"}
                      onClick={() => void handleDownloadBackup(record)}
                    >
                      Download
                    </Button>
                  </div>
                ))
              ) : (
                <div className="px-4 py-8 text-center">
                  <Database size={26} className="mx-auto mb-2" style={{ color: "var(--text-tertiary)" }} />
                  <p className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
                    No backups yet
                  </p>
                  <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
                    Create the first backup before making risky system changes.
                  </p>
                </div>
              )}
            </div>
          </div>
        </Card>

        <div className="space-y-5">
          <Card title="Validation Result" subtitle="Use this before any restore drill.">
            {validation ? (
              <div className="space-y-3">
                <div className="flex items-center gap-2">
                  <CheckCircle2 size={18} style={{ color: "var(--success-600)" }} />
                  <span className="text-sm font-bold" style={{ color: "var(--success-700)" }}>
                    Package is valid
                  </span>
                </div>
                <div className="grid gap-2 text-sm" style={{ color: "var(--text-secondary)" }}>
                  <div className="flex justify-between gap-3">
                    <span>Objects</span>
                    <strong style={{ color: "var(--text-primary)" }}>{validation.object_count}</strong>
                  </div>
                  <div className="flex justify-between gap-3">
                    <span>Media files</span>
                    <strong style={{ color: "var(--text-primary)" }}>{validation.media_file_count}</strong>
                  </div>
                  <div className="flex justify-between gap-3">
                    <span>Created</span>
                    <strong className="text-right" style={{ color: "var(--text-primary)" }}>
                      {formatDate(validation.created_at)}
                    </strong>
                  </div>
                </div>
                <p className="break-all rounded-[var(--radius-md)] px-3 py-2 text-xs" style={{ background: "var(--gray-50)", color: "var(--text-tertiary)" }}>
                  {validation.sha256}
                </p>
              </div>
            ) : (
              <div className="rounded-[var(--radius-md)] border border-dashed p-4 text-sm" style={{ borderColor: "var(--border-default)", color: "var(--text-secondary)" }}>
                Select a backup zip package to verify the manifest, checksum, database payload, and media paths.
              </div>
            )}
          </Card>

          <Card title="Restore Guardrails" subtitle="Live restore is deliberately gated.">
            <div className="space-y-2">
              {restoreSteps.map((step, index) => (
                <div key={step} className="flex items-center gap-3">
                  <span className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full text-xs font-bold" style={{ background: "var(--primary-50)", color: "var(--primary-700)" }}>
                    {index + 1}
                  </span>
                  <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                    {step}
                  </span>
                </div>
              ))}
            </div>
            <div className="mt-4 rounded-[var(--radius-md)] border p-3" style={{ background: "var(--warning-50)", borderColor: "var(--warning-200)" }}>
              <div className="flex items-start gap-2">
                <Lock size={16} className="mt-0.5 flex-shrink-0" style={{ color: "var(--warning-700)" }} />
                <p className="text-sm leading-5" style={{ color: "var(--warning-800)" }}>
                  Restore execution is locked unless `BACKUP_RESTORE_ENABLED=true` is set and a maintenance runbook is active.
                </p>
              </div>
            </div>
          </Card>
        </div>
      </section>
    </div>
  );
}

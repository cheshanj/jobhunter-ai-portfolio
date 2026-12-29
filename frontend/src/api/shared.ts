export interface ActionResult {
  ok: boolean
}

export interface AuditEvent {
  id: number
  user_id: number | null
  event_type: string
  entity_type: string | null
  entity_id: string | null
  summary: string | null
  metadata: string | null
  created_at: string
}

export interface TaskRecord {
  id: string
  kind: string
  label: string | null
  status: string
  created_at: string
  started_at: string | null
  finished_at: string | null
  message: string | null
  result: unknown
  error: string | null
  attempts?: number
  worker_id?: string | null
  progress_current?: number | null
  progress_total?: number | null
}

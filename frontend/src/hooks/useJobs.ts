import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { jobsApi, type ListJobsParams } from '../api/jobs'

export const jobKeys = {
  all: ['jobs'] as const,
  list: (params: ListJobsParams) => [...jobKeys.all, 'list', params] as const,
  queueCounts: (params: ListJobsParams) => [...jobKeys.all, 'queue-counts', params] as const,
  detail: (id: number | null | undefined) => [...jobKeys.all, 'detail', id] as const,
  stats: ['job-stats'] as const,
}

export function useJobs(params: ListJobsParams = {}) {
  return useQuery({
    queryKey: jobKeys.list(params),
    queryFn: () => jobsApi.list(params),
  })
}

export function useJobQueueCounts(params: ListJobsParams = {}) {
  return useQuery({
    queryKey: jobKeys.queueCounts(params),
    queryFn: () => jobsApi.queueCounts(params),
  })
}

export function useJobStats() {
  return useQuery({ queryKey: jobKeys.stats, queryFn: jobsApi.stats })
}

export function useJobDetail(id: number | null | undefined) {
  return useQuery({
    queryKey: jobKeys.detail(id),
    queryFn: () => jobsApi.get(id as number),
    enabled: id != null,
  })
}

export function useJobRowAction() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, action }: { id: number; action: 'save' | 'unsave' | 'hide' | 'view' }) => {
      if (action === 'save') return jobsApi.save(id)
      if (action === 'unsave') return jobsApi.unsave(id)
      if (action === 'hide') return jobsApi.hide(id)
      return jobsApi.view(id)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: jobKeys.all })
      qc.invalidateQueries({ queryKey: jobKeys.stats })
    },
  })
}

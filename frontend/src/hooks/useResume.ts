import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { resumeApi, type UserProfile } from '../api/resume'

export const resumeKeys = {
  all: ['resume'] as const,
  active: ['resume-active'] as const,
  history: ['resume-history'] as const,
  profile: ['profile'] as const,
  gaps: (jobId: number | null | undefined) => [...resumeKeys.all, 'gaps', jobId] as const,
  draft: (jobId: number | null | undefined) => [...resumeKeys.all, 'draft', jobId] as const,
  tailored: (jobId: number | null | undefined) => [...resumeKeys.all, 'tailored', jobId] as const,
  tailoringHistory: (jobId: number | null | undefined) => [...resumeKeys.all, 'tailoring-history', jobId] as const,
}

export function useActiveResume() {
  return useQuery({ queryKey: resumeKeys.active, queryFn: resumeApi.activeOrNull, retry: false })
}

export function useResumeHistory() {
  return useQuery({ queryKey: resumeKeys.history, queryFn: resumeApi.history })
}

export function useUserProfile() {
  return useQuery({ queryKey: resumeKeys.profile, queryFn: resumeApi.getProfileOrNull, retry: false })
}

export function useResumeGaps(jobId: number | null | undefined) {
  return useQuery({
    queryKey: resumeKeys.gaps(jobId),
    queryFn: () => resumeApi.gaps(jobId as number),
    enabled: jobId != null,
  })
}

export function useResumeDraft(jobId: number | null | undefined) {
  return useQuery({
    queryKey: resumeKeys.draft(jobId),
    queryFn: () => resumeApi.draft(jobId as number),
    enabled: jobId != null,
  })
}

export function useTailoredBullets(jobId: number | null | undefined) {
  return useQuery({
    queryKey: resumeKeys.tailored(jobId),
    queryFn: () => resumeApi.getTailoredBullets(jobId as number).catch(e => {
      if ((e as Error).message.includes('404') || (e as Error).message.includes('No tailored')) return null
      throw e
    }),
    enabled: jobId != null,
    retry: false,
  })
}

export function useTailoringHistory(jobId: number | null | undefined) {
  return useQuery({
    queryKey: resumeKeys.tailoringHistory(jobId),
    queryFn: () => resumeApi.tailoringHistory(jobId as number),
    enabled: jobId != null,
  })
}

export function useUpdateUserProfile() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (profile: Partial<UserProfile>) => resumeApi.updateProfile(profile),
    onSuccess: () => qc.invalidateQueries({ queryKey: resumeKeys.profile }),
  })
}

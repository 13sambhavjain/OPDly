import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo } from 'react'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import type { Medicine, Values } from '@/lib/visit'

export type Drug = Schemas['DrugOut']
export type DrugDetail = Schemas['DrugDetailOut']
export type Rule = Schemas['RuleOut']
export type SamplePatient = Schemas['SamplePatient']
export type DoseSuggestion = Schemas['DoseSuggestionOut']

/** The clinic's medicines. They change rarely, so a minute-old copy is fine. */
export function useDrugs(includeInactive = false) {
  return useQuery({
    queryKey: ['drugs', { includeInactive }],
    queryFn: () =>
      unwrap(
        api.GET('/api/medicines/drugs', {
          params: { query: { include_inactive: includeInactive } },
        }),
      ),
    staleTime: 60_000,
  })
}

export function useDrug(drugId: number) {
  return useQuery({
    queryKey: ['drugs', drugId],
    queryFn: () =>
      unwrap(api.GET('/api/medicines/drugs/{drug_id}', { params: { path: { drug_id: drugId } } })),
  })
}

/**
 * The medicine's rules, drafts included, tried on sample patients. `samples`
 * null means the clinic's own sample patients.
 */
export function useTryRules(drugId: number, samples: SamplePatient[] | null, enabled = true) {
  return useQuery({
    queryKey: ['drugs', drugId, 'try', samples],
    enabled,
    queryFn: () =>
      unwrap(
        api.POST('/api/medicines/drugs/{drug_id}/try', {
          params: { path: { drug_id: drugId } },
          body: { samples },
        }),
      ),
  })
}

export function useSetRuleStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ ruleId, status }: { ruleId: number; status: Rule['status'] }) =>
      unwrap(
        api.PUT('/api/medicines/rules/{rule_id}/status', {
          params: { path: { rule_id: ruleId } },
          body: { status: status as Schemas['RuleStatusIn']['status'] },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['drugs'] }),
    onError: (error) => toast.error(error.message),
  })
}

/**
 * What each picked medicine's live rules fill in for this patient (D-0012).
 * The visit fields on screen are sent along, so a weight just typed counts
 * before it is saved.
 */
export function useDoseSuggestions(visitId: number, medicines: Medicine[], extra: Values) {
  const drugIds = [...new Set(medicines.map((m) => m.drug_id).filter((id) => id != null))].sort(
    (a, b) => a - b,
  )
  const query = useQuery({
    queryKey: ['dose-suggestions', visitId, drugIds, extra],
    queryFn: () =>
      unwrap(
        api.POST('/api/visits/{visit_id}/dose-suggestions', {
          params: { path: { visit_id: visitId } },
          body: { drug_ids: drugIds, extra },
        }),
      ),
    enabled: drugIds.length > 0,
    // Keep showing the last answer while a new weight is being checked.
    placeholderData: keepPreviousData,
  })
  const byDrug = useMemo(() => new Map((query.data ?? []).map((s) => [s.drug_id, s])), [query.data])
  // True once the answer is for exactly these medicines and fields.
  const current = query.isSuccess && !query.isPlaceholderData && !query.isFetching
  return { byDrug, current }
}

/** "Paracetamol 250 mg/5 ml + Chlorpheniramine 2 mg" */
export function ingredientsText(drug: Drug): string {
  return drug.ingredients.map((i) => (i.strength ? `${i.name} ${i.strength}` : i.name)).join(' + ')
}

/** "6 months", "3 y", "3 y 6 m" */
export function sampleAge(sample: SamplePatient): string {
  const months = sample.age_months ?? 0
  if (sample.age_years === 0) return `${months} months`
  return months ? `${sample.age_years} y ${months} m` : `${sample.age_years} y`
}

export type DrugIn = Schemas['DrugIn']
export type RuleIn = Schemas['RuleIn']
export type RuleCondition = Schemas['RuleCondition']

/** Add a medicine (`id` null) or change one. Doctors only (slice 10). */
export function useSaveDrug() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: DrugIn }) =>
      unwrap(
        id === null
          ? api.POST('/api/medicines/drugs', { body })
          : api.PUT('/api/medicines/drugs/{drug_id}', { params: { path: { drug_id: id } }, body }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['drugs'] }),
    onError: (error) => toast.error(error.message),
  })
}

/** Add a rule to a medicine (`ruleId` null) or change one. A changed live rule goes back to draft. */
export function useSaveRule(drugId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ ruleId, body }: { ruleId: number | null; body: RuleIn }) =>
      unwrap(
        ruleId === null
          ? api.POST('/api/medicines/drugs/{drug_id}/rules', {
              params: { path: { drug_id: drugId } },
              body,
            })
          : api.PUT('/api/medicines/rules/{rule_id}', {
              params: { path: { rule_id: ruleId } },
              body,
            }),
      ),
    onSuccess: (rule) => {
      queryClient.invalidateQueries({ queryKey: ['drugs'] })
      toast.success(
        rule.back_to_draft ? 'Saved. The rule is back in draft: try it again.' : 'Saved',
      )
    },
    onError: (error) => toast.error(error.message),
  })
}

export function useDeleteRule() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (ruleId: number) =>
      unwrap(
        api.DELETE('/api/medicines/rules/{rule_id}', { params: { path: { rule_id: ruleId } } }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['drugs'] }),
    onError: (error) => toast.error(error.message),
  })
}

/** Put a medicine's rules in a new order. Live rules that move go back to draft. */
export function useOrderRules(drugId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (ruleIds: number[]) =>
      unwrap(
        api.PUT('/api/medicines/drugs/{drug_id}/rule-order', {
          params: { path: { drug_id: drugId } },
          body: { rule_ids: ruleIds },
        }),
      ),
    onSuccess: (drug) => queryClient.setQueryData(['drugs', drugId], drug),
    onError: (error) => toast.error(error.message),
  })
}

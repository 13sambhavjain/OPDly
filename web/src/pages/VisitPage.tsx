import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { atLeast, useMe } from '@/lib/auth'
import { formatDate } from '@/lib/format'

type Visit = Schemas['VisitOut']

/**
 * The visit screen. For now: the patient header, past visits and one note.
 * The structured sections (symptoms, medicines, tests...) come next.
 */
export function VisitPage() {
  const visitId = Number(useParams().visitId)
  const { data: me } = useMe()
  const visit = useQuery({
    queryKey: ['visit', visitId],
    queryFn: () =>
      unwrap(api.GET('/api/visits/{visit_id}', { params: { path: { visit_id: visitId } } })),
  })

  if (visit.isError) return <p className="text-destructive">{visit.error.message}</p>
  if (!visit.data || !me) return <p className="text-muted-foreground">Loading…</p>

  const { patient } = visit.data
  const editable = atLeast(me.role, 'doctor') && visit.data.status === 'in_progress'

  return (
    <div className="grid gap-6">
      <Link to="/queue" className="flex items-center gap-1 text-sm text-muted-foreground">
        <ArrowLeft className="size-4" /> Queue
      </Link>

      <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
        <div>
          <h1 className="text-2xl font-semibold">{patient.name}</h1>
          <p className="text-muted-foreground">
            {patient.age} · <span className="capitalize">{patient.gender}</span> ·{' '}
            {patient.clinic_patient_id}
            {patient.place && ` · ${patient.place}`}
            {patient.phone && ` · ${patient.phone}`}
          </p>
        </div>
        {visit.data.token_number && <Badge variant="outline">Token {visit.data.token_number}</Badge>}
        <Badge variant={editable ? 'default' : 'secondary'}>
          {visit.data.status === 'in_progress' ? 'In progress' : 'Finished'}
        </Badge>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* key: a different visit starts a fresh editor with its own notes */}
        <NotesCard key={visit.data.id} visit={visit.data} editable={editable} />

        <Card>
          <CardHeader>
            <CardTitle>Past visits</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4">
            {visit.data.past_visits.length === 0 && (
              <p className="text-sm text-muted-foreground">First visit.</p>
            )}
            {visit.data.past_visits.map((past) => (
              <div key={past.id} className="grid gap-1">
                <p className="text-sm font-medium">{formatDate(past.started_at)}</p>
                <p className="text-sm whitespace-pre-line text-muted-foreground">
                  {past.notes || 'No notes.'}
                </p>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function NotesCard({ visit, editable }: { visit: Visit; editable: boolean }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [notes, setNotes] = useState(visit.notes)
  const params = { params: { path: { visit_id: visit.id } } }

  const saveNotes = useMutation({
    mutationFn: () => unwrap(api.PUT('/api/visits/{visit_id}/notes', { ...params, body: { notes } })),
    onSuccess: (data) => {
      queryClient.setQueryData(['visit', visit.id], data)
      toast.success('Notes saved')
    },
    onError: (error) => toast.error(error.message),
  })
  const finish = useMutation({
    mutationFn: async () => {
      if (notes !== visit.notes) await saveNotes.mutateAsync()
      return unwrap(api.POST('/api/visits/{visit_id}/finish', params))
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['queue'] })
      toast.success('Visit finished')
      navigate('/queue')
    },
    onError: (error) => toast.error(error.message),
  })

  return (
    <Card className="lg:col-span-2">
      <CardHeader>
        <CardTitle>Notes</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        <Textarea
          rows={10}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          readOnly={!editable}
          placeholder={editable ? 'Symptoms, findings, advice…' : ''}
        />
        {editable && (
          <div className="flex gap-2">
            <Button
              variant="outline"
              disabled={saveNotes.isPending || notes === visit.notes}
              onClick={() => saveNotes.mutate()}
            >
              Save notes
            </Button>
            <Button className="ml-auto" disabled={finish.isPending} onClick={() => finish.mutate()}>
              Finish visit
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

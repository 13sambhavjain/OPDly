import { useMutation, useQuery } from '@tanstack/react-query'
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { api, unwrap } from '@/api/client'
import { LanguageSwitch } from '@/components/LanguageSwitch'
import { type Intake, PatientForm } from '@/components/PatientForm'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Card, CardContent } from '@/components/ui/card'
import { deviceKey } from '@/lib/device'
import { formatTime } from '@/lib/format'
import { useLang } from '@/lib/i18n'
import { rememberTokenName } from '@/lib/myTokens'

/** The public form a patient opens by scanning the clinic's QR code. */
export function JoinPage() {
  const { slug = '' } = useParams()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()
  const [lang, setLang, t] = useLang()

  const clinic = useQuery({
    queryKey: ['public-clinic', slug],
    queryFn: () => unwrap(api.GET('/api/public/clinics/{slug}', { params: { path: { slug } } })),
  })

  const join = useMutation({
    mutationFn: ({ intake, code }: { intake: Intake; code: string }) =>
      unwrap(
        api.POST('/api/public/clinics/{slug}/join', {
          params: { path: { slug } },
          body: { ...intake, code, device_key: deviceKey(), language: lang },
        }),
      ),
    onSuccess: (result, { intake }) => {
      rememberTokenName(result.status_key, intake.name)
      navigate(`/status/${result.status_key}`, {
        state: { alreadyJoined: result.already_joined, joinUrl: location.pathname + location.search },
      })
    },
  })

  return (
    <div className="min-h-svh bg-muted/40">
      <div className="mx-auto max-w-md px-4 py-6">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">{clinic.data?.name ?? ' '}</h1>
            <p className="text-sm text-muted-foreground">{t.joinTitle}</p>
          </div>
          <LanguageSwitch lang={lang} onChange={setLang} />
        </div>

        {clinic.isError && (
          <Alert variant="destructive">
            <AlertDescription>{t.notFound}</AlertDescription>
          </Alert>
        )}

        {clinic.data && (
          <Card>
            <CardContent className="grid gap-5">
              <OpdHours
                label={t.hoursToday}
                closedLabel={t.closedToday}
                hours={clinic.data.hours_today}
              />
              {!clinic.data.is_open ? (
                <Alert>
                  <AlertDescription>{t.closed}</AlertDescription>
                </Alert>
              ) : (
                <PatientForm
                  key={lang}
                  t={t}
                  phoneRequired={clinic.data.phone_required}
                  publicForm={{ initialCode: searchParams.get('code') ?? '' }}
                  busy={join.isPending}
                  submitLabel={t.submit}
                  onSubmit={(intake, code) => join.mutate({ intake, code })}
                  footer={
                    join.error && (
                      <Alert variant="destructive">
                        <AlertDescription>{join.error.message}</AlertDescription>
                      </Alert>
                    )
                  }
                />
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}

function OpdHours({
  label,
  closedLabel,
  hours,
}: {
  label: string
  closedLabel: string
  hours: { start: string; end: string }[]
}) {
  return (
    <p className="text-sm text-muted-foreground">
      {label}:{' '}
      {hours.length === 0
        ? closedLabel
        : hours.map((w) => `${formatTime(w.start)} – ${formatTime(w.end)}`).join(', ')}
    </p>
  )
}

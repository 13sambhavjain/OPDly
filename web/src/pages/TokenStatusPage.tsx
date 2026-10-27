import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { api, unwrap, type Schemas } from '@/api/client'
import { LanguageSwitch } from '@/components/LanguageSwitch'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Card, CardContent } from '@/components/ui/card'
import { useLang } from '@/lib/i18n'
import { tokenName } from '@/lib/myTokens'
import { cn } from '@/lib/utils'

type Status = Schemas['PublicTokenOut']['status']
const FINISHED: Status[] = ['done', 'cancelled', 'expired']

/** The patient's live status page, opened after joining. */
export function TokenStatusPage() {
  const { statusKey = '' } = useParams()
  const location = useLocation()
  // Set by the join form: whether this phone had already joined, and the form's
  // link (with today's code) for adding a family member.
  const { alreadyJoined, joinUrl } =
    (location.state as { alreadyJoined?: boolean; joinUrl?: string } | null) ?? {}
  const [lang, setLang, t] = useLang()
  // Only on the phone that joined; the server never sends the name.
  const [name] = useState(() => tokenName(statusKey))

  const token = useQuery({
    queryKey: ['public-token', statusKey],
    queryFn: () =>
      unwrap(
        api.GET('/api/public/tokens/{status_key}', {
          params: { path: { status_key: statusKey } },
        }),
      ),
    // Check every 5 seconds until the visit is over.
    refetchInterval: (query) =>
      query.state.data && FINISHED.includes(query.state.data.status) ? false : 5000,
  })

  const data = token.data
  return (
    <div className="min-h-svh bg-muted/40">
      <div className="mx-auto max-w-md px-4 py-6">
        <div className="mb-4 flex items-center justify-between">
          <h1 className="text-xl font-semibold">{data?.clinic_name ?? ' '}</h1>
          <LanguageSwitch lang={lang} onChange={setLang} />
        </div>

        {token.isError && (
          <Alert variant="destructive">
            <AlertDescription>{t.notFound}</AlertDescription>
          </Alert>
        )}

        {data && (
          <div className="grid gap-4">
            {alreadyJoined && (
              <Alert>
                <AlertDescription>{t.alreadyJoined}</AlertDescription>
              </Alert>
            )}
            <Card className={cn(data.status === 'called' && 'ring-2 ring-green-600')}>
              <CardContent className="grid justify-items-center gap-2 py-6 text-center">
                {name && <p className="text-lg font-medium">{name}</p>}
                <p className="text-sm text-muted-foreground">{t.yourToken}</p>
                <p className="text-7xl font-bold tabular-nums">{data.number}</p>
                <p
                  className={cn(
                    'text-lg font-medium',
                    data.status === 'called' && 'text-green-700',
                  )}
                >
                  {t[data.status]}
                </p>
                {data.status === 'waiting' && (
                  <p className="text-muted-foreground">
                    {data.ahead === 0 ? t.noOneAhead : t.aheadOfYou(data.ahead)}
                  </p>
                )}
              </CardContent>
            </Card>
            {data.now_serving.length > 0 && !FINISHED.includes(data.status) && (
              <p className="text-center text-sm text-muted-foreground">
                {t.nowWithDoctor}: {data.now_serving.join(', ')}
              </p>
            )}
            {!FINISHED.includes(data.status) && (
              <p className="text-center text-xs text-muted-foreground">{t.keepOpen}</p>
            )}
            <Link
              to={joinUrl ?? `/join/${data.clinic_slug}`}
              className="text-center text-sm text-primary underline underline-offset-4"
            >
              {t.addFamilyMember}
            </Link>
          </div>
        )}
      </div>
    </div>
  )
}

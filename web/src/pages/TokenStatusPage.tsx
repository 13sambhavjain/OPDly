import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { api, unwrap, type Schemas } from '@/api/client'
import { LanguageSwitch } from '@/components/LanguageSwitch'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Card, CardContent } from '@/components/ui/card'
import { useLang } from '@/lib/i18n'
import { usePollInterval, useTokenLive } from '@/lib/live'
import { tokenName } from '@/lib/myTokens'
import { cn } from '@/lib/utils'

type PublicToken = Schemas['PublicTokenOut']
type Status = PublicToken['status']
const FINISHED: Status[] = ['done', 'cancelled', 'expired']

/** Nothing more can happen: finished, and not on the way to the nurses. */
const isOver = (token: PublicToken) => FINISHED.includes(token.status) && !token.go_to_nurse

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
  const pollEvery = usePollInterval(5000)

  const token = useQuery({
    queryKey: ['public-token', statusKey],
    queryFn: () =>
      unwrap(
        api.GET('/api/public/tokens/{status_key}', {
          params: { path: { status_key: statusKey } },
        }),
      ),
    // Keep checking until the visit is over. The stream below says when to look sooner.
    refetchInterval: (query) => (query.state.data && isOver(query.state.data) ? false : pollEvery),
  })

  const data = token.data
  useTokenLive(statusKey, data !== undefined && !isOver(data))
  // Called in, or sent on to the nurses: where the patient has to go now.
  const goNow = data?.status === 'called' || data?.go_to_nurse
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
            <Card className={cn(goNow && 'ring-2 ring-green-600')}>
              <CardContent className="grid justify-items-center gap-2 py-6 text-center">
                {name && <p className="text-lg font-medium">{name}</p>}
                <p className="text-sm text-muted-foreground">{t.yourToken}</p>
                <p className="text-7xl font-bold tabular-nums">{data.number}</p>
                <p className={cn('text-lg font-medium', goNow && 'text-green-700')}>
                  {data.go_to_nurse ? t.goToNurse : t[data.status]}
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
            {!isOver(data) && (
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

import { QRCodeSVG } from 'qrcode.react'
import { formatDate } from '@/lib/format'
import { useQueueDisplay } from '@/lib/queue'

/**
 * Full-screen page for the screen in the waiting room: the day's QR code and
 * code, and who is being called. Runs on a device logged in as staff.
 */
export function DisplayPage() {
  const { data } = useQueueDisplay()
  if (!data) return null

  const joinUrl = `${window.location.origin}/join/${data.clinic_slug}?code=${data.join_code}`
  return (
    <div className="grid min-h-svh grid-cols-1 bg-background md:grid-cols-2">
      <div className="flex flex-col items-center justify-center gap-6 p-8">
        <h1 className="text-center text-4xl font-semibold">{data.clinic_name}</h1>
        {data.is_open ? (
          <>
            <div className="rounded-2xl border p-6">
              <QRCodeSVG value={joinUrl} size={320} marginSize={1} />
            </div>
            <p className="text-center text-2xl">
              Scan to join the queue · <span lang="hi">कतार में जुड़ने के लिए स्कैन करें</span>
            </p>
            <p className="text-center text-xl text-muted-foreground">
              Today's code · आज का कोड{' '}
              <span className="ml-2 font-mono text-5xl font-bold text-foreground">
                {data.join_code}
              </span>
            </p>
          </>
        ) : (
          <p className="text-2xl text-muted-foreground">
            OPD is closed now · ओपीडी अभी बंद है
          </p>
        )}
        <p className="text-muted-foreground">{formatDate(data.date)}</p>
      </div>
      <div className="flex flex-col items-center justify-center gap-6 bg-muted p-8">
        <p className="text-3xl text-muted-foreground">Now calling · अभी बुलाया गया</p>
        {data.now_calling.length > 0 ? (
          <div className="flex flex-wrap justify-center gap-6">
            {data.now_calling.map((number) => (
              <span key={number} className="text-9xl font-bold tabular-nums">
                {number}
              </span>
            ))}
          </div>
        ) : (
          <span className="text-6xl text-muted-foreground">—</span>
        )}
        <p className="text-2xl text-muted-foreground">Waiting · प्रतीक्षा में: {data.waiting}</p>
      </div>
    </div>
  )
}

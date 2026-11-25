import { Check, LoaderCircle, Plus, Sparkles, X } from 'lucide-react'
import { useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import {
  SECTION_NAME,
  type Suggestion,
  suggestionText,
  useFillFromText,
  useJob,
  withSuggestion,
} from '@/lib/assist'
import type { Content } from '@/lib/visit'

/**
 * Fill from text (requirements §10, D-0017). The doctor types or dictates what
 * they found, with the keyboard's microphone, and gets back suggestions: which
 * part is a symptom, which a medicine, and so on. Each is added to the visit
 * only when the doctor chooses it, and stays editable there (principle 3).
 */
export function FillFromTextCard({
  visitId,
  draft,
  heldBy,
  onAdd,
}: {
  visitId: number
  draft: Content
  /** Who else is editing the section a suggestion would go in, if anyone (D-0016). */
  heldBy: (section: Suggestion['section']) => string | undefined
  onAdd: (suggestions: Suggestion[]) => void
}) {
  const [text, setText] = useState('')
  const [jobId, setJobId] = useState<number>()
  // Suggestions the doctor turned down.
  const [dismissed, setDismissed] = useState<Set<number>>(new Set())
  const ask = useFillFromText(visitId)
  const job = useJob(jobId)

  const reading = ask.isPending || job.data?.status === 'queued' || job.data?.status === 'running'
  const suggestions = (job.data?.suggestions ?? []).filter((s) => !dismissed.has(s.id))
  // What can still be added: not in the visit yet, and its section not in someone else's hands.
  const addable = suggestions.filter((s) => withSuggestion(draft, s) !== null && !heldBy(s.section))

  function suggest() {
    setDismissed(new Set())
    ask.mutate(text, { onSuccess: (created) => setJobId(created.id) })
  }

  function clear() {
    setText('')
    setJobId(undefined)
    setDismissed(new Set())
  }

  return (
    <Card id="fill-from-text">
      <CardHeader>
        <CardTitle>Fill from text</CardTitle>
        <CardDescription>
          Type or dictate what you found; the microphone on the keyboard works here. You get
          suggestions for where each part goes. Nothing is added until you choose it.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <Textarea
          aria-label="Text to fill the visit from"
          rows={3}
          placeholder="e.g. fever for 3 days, dry cough, paracetamol twice a day for 3 days, advise CBC"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" disabled={!text.trim() || reading} onClick={suggest}>
            {reading ? <LoaderCircle className="animate-spin" /> : <Sparkles />}
            {reading ? 'Reading…' : 'Suggest fields'}
          </Button>
          {(text || jobId !== undefined) && (
            <Button variant="ghost" size="sm" onClick={clear}>
              Clear
            </Button>
          )}
        </div>

        {job.data?.status === 'failed' && (
          <p role="alert" className="text-sm text-destructive">
            {job.data.error} What you typed is still here.
          </p>
        )}
        {job.data?.status === 'done' && suggestions.length === 0 && (
          <p className="text-sm text-muted-foreground">Nothing to suggest from this text.</p>
        )}

        {suggestions.length > 0 && (
          <div className="grid gap-2">
            <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
              Suggestions
            </p>
            <ul className="grid gap-1.5">
              {suggestions.map((suggestion) => {
                const added = withSuggestion(draft, suggestion) === null
                const holder = heldBy(suggestion.section)
                return (
                  <li
                    key={suggestion.id}
                    className="flex items-start gap-2 rounded-lg border px-2.5 py-1.5"
                  >
                    <Badge variant="secondary" className="mt-0.5 shrink-0">
                      {SECTION_NAME[suggestion.section]}
                    </Badge>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm whitespace-pre-line">
                        {suggestionText(suggestion.section, suggestion.values)}
                      </p>
                      {holder && !added && (
                        <p className="text-xs text-muted-foreground">
                          {holder} is editing that section.
                        </p>
                      )}
                    </div>
                    {added ? (
                      <span className="flex items-center gap-1 text-xs text-muted-foreground">
                        <Check className="size-3.5" /> In the visit
                      </span>
                    ) : (
                      <>
                        <Button
                          variant="outline"
                          size="xs"
                          disabled={Boolean(holder)}
                          aria-label={`Add ${suggestionText(suggestion.section, suggestion.values)}`}
                          onClick={() => onAdd([suggestion])}
                        >
                          <Plus /> Add
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon-xs"
                          aria-label={`Dismiss ${suggestionText(suggestion.section, suggestion.values)}`}
                          onClick={() => setDismissed((d) => new Set(d).add(suggestion.id))}
                        >
                          <X />
                        </Button>
                      </>
                    )}
                  </li>
                )
              })}
            </ul>
            {addable.length > 1 && (
              <div>
                <Button variant="outline" size="sm" onClick={() => onAdd(addable)}>
                  <Plus /> Add all {addable.length}
                </Button>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

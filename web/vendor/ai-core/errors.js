/** One set of error codes for every provider. Applications show `message(...)` or their own words. */
import { classify as RULES, messages as MESSAGES } from './contract.js'

const codes                            = RULES.codes
const statuses                            = RULES.status
const text = RULES.text.map(([code, pattern]) => [code, new RegExp(pattern, 'i')]         )

export class AiError extends Error {
           code
  /** The server's own words, cut short. */
           detail
           status
           retry_after
  /** The server was not reached: nothing left this computer. */
           never_sent

  constructor(code           , detail = '', info              = {}) {
    super(detail ? `${code}: ${detail}` : code)
    this.name = 'AiError'
    this.code = code
    this.detail = detail.slice(0, 300)
    this.status = info.status
    this.retry_after = info.retry_after
    this.never_sent = info.never_sent ?? false
  }

  get retryable()          {
    return MESSAGES[this.code].retry
  }
}

export function message(error                     , language           = 'ru', values                                    = {})         {
  const entry = MESSAGES[typeof error === 'string' ? error : error.code]
  return entry[language].replaceAll('{name}', values.name || '?').replaceAll('{model}', values.model || '?')
}

export const asObject = (v         )       => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v        ) : {})
const str = (v         )                => (typeof v === 'string' ? v : null)

/** The machine-readable code and the text of an error, or null when the data is not an error. */
export function errorOf(data         )                                 {
  const top = asObject(Array.isArray(data) ? data[0] : data) // Gemini wraps some errors in a list
  const err = top['error']
  if (err === undefined || err === null) {
    const said = str(top['message']) ?? str(top['detail'])
    return said !== null && top['choices'] === undefined ? [null, said.slice(0, 300)] : null
  }
  if (!err) return null
  if (typeof err !== 'object') return [null, String(err).slice(0, 300)]
  const e = asObject(err)
  const said = (str(e['message']) ?? '').slice(0, 300)
  const meta = asObject(e['metadata'])
  if (meta['limit_usd'] !== undefined || meta['limit_source']) return ['insufficient_quota', said]
  const known = [e['code'], meta['error_type'], asObject(e['details'])['error_code'], e['type']].find(c => typeof c === 'string' && c in codes)
  return [str(known) ?? str(e['code']), said]
}

export function bodyError(body        )                          {
  const trimmed = body.trim()
  try {
    return errorOf(JSON.parse(trimmed)) ?? [null, trimmed.slice(0, 300)]
  } catch {
    return [null, trimmed.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 300)]
  }
}

export function classifyText(said        )                   {
  const t = said.replaceAll('’', "'")
  return text.find(([, pattern]) => pattern.test(t))?.[0] ?? null
}

/** The code for an error the server put into its answer. */
export function classifyKnown(code               , said        , status         , otherwise           )            {
  return (code !== null ? codes[code] : undefined) ?? classifyText(said) ?? statuses[String(status)] ?? otherwise
}

function retryAfter(value                           )                     {
  const seconds = value ? Number(value) : NaN // an HTTP date is treated as not given
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : undefined
}

export function classifyHttp(status        , body        , headers                         = {})          {
  const [code, said] = bodyError(body)
  const wait = Object.entries(headers).find(([name]) => name.toLowerCase() === 'retry-after')?.[1]
  const found = status === 401 ? 'unauthorized' : status === 402 ? 'no-credits' : classifyKnown(code, said, status, status >= 500 ? 'server' : 'bad-request')
  const retry_after = retryAfter(wait)
  return new AiError(found, said || `HTTP ${status}`, { status, ...(retry_after !== undefined ? { retry_after } : {}) })
}

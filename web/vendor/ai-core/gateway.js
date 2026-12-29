/**
 * Sends requests: consent, secrets, context, limits, queue, retries, timeouts, backup model, figures.
 *
 * Works with any HTTP client through `Transport`; `fetchTransport` is the usual one. Nothing is
 * invented: counts and speeds the server gave are kept apart from what was measured or estimated here.
 */
import { estimateMessages, estimateTokens, fitContext } from './context.js'
import { AiError, bodyError, classifyHttp } from './errors.js'
import { LimitKeeper, MemoryStore, Slots, cancelled, retryDelay,                                     } from './limits.js'
import { redact } from './privacy.js'
import { Interrupted, StreamReader, applyDetails, applyShow, buildChat, buildDetails, buildModels, parseJsonAnswer, parseModels,                  } from './protocol.js'
import { KINDS, PROVIDERS, connection,                               } from './registry.js'
import { capable, fallbackAllowed } from './routing.js'
import { windowOf,                                                                                                                                        } from './types.js'

/** A careful guess for a local server that does not say its context. */
export const UNKNOWN_LOCAL_WINDOW = 8192

function pause(seconds        , signal              )                {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(cancelled())
    const stop = () => {
      clearTimeout(timer)
      reject(cancelled())
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', stop)
      resolve()
    }, seconds * 1000)
    signal?.addEventListener('abort', stop, { once: true })
  })
}

/** One request's stop button: the caller's signal, or no data in time. */
class Watch {
                   controller = new AbortController()
                   outer
          timer
  late = false
           signal = this.controller.signal
                   stop = () => this.controller.abort()

  constructor(outer                         ) {
    this.outer = outer
    if (outer?.aborted) this.stop()
    else outer?.addEventListener('abort', this.stop, { once: true })
  }
  /** The wait starts anew: nothing within `ms` stops the request. */
  within(ms        )       {
    clearTimeout(this.timer)
    this.timer = setTimeout(() => {
      this.late = true
      this.stop()
    }, ms)
  }
  /** Settles when the promise does or when the request is stopped, whichever comes first. */
  race   (promise            )             {
    return new Promise((resolve, reject) => {
      const stopped = () => reject(new Error('stopped'))
      if (this.signal.aborted) stopped()
      this.signal.addEventListener('abort', stopped, { once: true })
      promise.then(resolve, reject).finally(() => this.signal.removeEventListener('abort', stopped))
    })
  }
  /** Closes the connection if it is still open. */
  end()       {
    clearTimeout(this.timer)
    this.outer?.removeEventListener('abort', this.stop)
    this.stop()
  }
}

export class Gateway {
                   transport
                   keeper
                   sleep
                   clock
                   queues = new Map               ()
  /** Counted/estimated tokens of a model, from its last answer. */
                   ratios = new Map                ()

  constructor(transport           , options                 = {}) {
    this.transport = transport
    this.keeper = new LimitKeeper(options.store ?? new MemoryStore())
    this.sleep = options.sleep ?? pause
    this.clock = options.clock ?? (() => performance.now())
  }

  // ---------- models ----------
          async json(request             , conn            , seconds        , signal              )                   {
    const watch = new Watch(signal)
    watch.within(seconds * 1000)
    let response
    let body = ''
    try {
      response = await watch.race(this.transport.open(request, { connect_seconds: conn.connect_seconds, signal: watch.signal }))
      const parts = response.chunks()[Symbol.asyncIterator]()
      for (let p = await watch.race(parts.next()); !p.done; p = await watch.race(parts.next())) body += p.value
    } catch (error) {
      if (error instanceof AiError) throw error
      throw signal?.aborted ? cancelled() : new AiError(watch.late ? 'timeout' : 'server', String(error))
    } finally {
      watch.end()
    }
    if (response.status >= 400) throw classifyHttp(response.status, body, response.headers)
    if (response.status < 200 || response.status >= 300) throw new AiError('bad-address', 'the server redirects elsewhere')
    try {
      return JSON.parse(body)
    } catch {
      throw new AiError('bad-address', bodyError(body)[1] || 'the answer is not JSON')
    }
  }

  /** The models a server offers, with what it says about them. `model` asks for more on one (Ollama). */
  async models(conn            , key                , { model = '', signal }                                           = {})                       {
    let models = parseModels(conn, await this.json(buildModels(conn, key), conn, 15, signal))
    for (const request of buildDetails(conn, key, model)) {
      let data
      try {
        data = await this.json(request, conn, 5, signal)
      } catch {
        if (signal?.aborted) throw cancelled()
        continue // optional: older versions do not have it
      }
      if (request.url.endsWith('/api/show')) models = models.map(m => (m.id === model ? applyShow(m, data) : m))
      else models = applyDetails(models, request.url, data)
      if (request.url.endsWith('/api/v1/models')) break
    }
    return models
  }

  async check(conn            , key                , options                           = {})                  {
    const started = this.clock()
    try {
      const models = (await this.models(conn, key, options)).filter(m => m.embeddings !== true || m.text)
      return { state: models.length ? 'online' : 'no-models', models, latency_ms: Math.round(this.clock() - started) }
    } catch (error) {
      if (!(error instanceof AiError)) throw error
      const states                                           = { unauthorized: 'unauthorized', unreachable: 'offline', timeout: 'offline' }
      return { state: states[error.code] ?? 'error', models: [], error }
    }
  }

  /** Asks the usual local addresses. Nothing on the network is scanned. */
  async detectLocal()                                                        {
    const local = KINDS.filter(k => PROVIDERS[k].place === 'local').map(kind => connection({ kind, connect_seconds: 2 }))
    const states = await Promise.all(local.map(async c => ({ connection: c, status: await this.check(c) })))
    return states.filter(s => s.status.state !== 'offline')
  }

  // ---------- chat ----------
          slots(conn            , limits        , info                       )        {
    const size = limits.parallel || (conn.network === 'internet' ? 4 : info?.parallel || 1)
    const slots = this.queues.get(conn.base_url) ?? new Slots(size, 0)
    this.queues.set(conn.base_url, slots)
    slots.size = size
    slots.waiting = limits.queue ?? 20
    return slots
  }

  /** How many requests each server has now and how many wait. */
  load()                                                      {
    return Object.fromEntries([...this.queues].map(([url, s]) => [url, { active: s.active, waiting: s.queue.length }]))
  }

  async complete(request             )                      {
    const out = { text: '', reasoning: '', tool_calls: []              , notices: []             }
    let stats
    for await (const e of this.stream(request)) {
      if (e.kind === 'text') out.text += e.text
      else if (e.kind === 'reasoning') out.reasoning += e.text
      else if (e.kind === 'tool_calls') out.tool_calls = e.tool_calls
      else if (e.kind === 'notice') out.notices.push(e.data)
      else if (e.kind === 'done') stats = e.stats
    }
    return { ...out, stats: stats , json: () => parseJsonAnswer(out.text) }
  }

  /**
   * Yields the answer as it arrives and ends with `done` and its figures. Throws AiError. To stop,
   * abort `request.signal`: the connection is closed at once, or the place in the queue given up.
   */
  async *stream(request             )                        {
    const origin = request
    for (;;) {
      let started = false
      try {
        for await (const event of this.run(request)) {
          started ||= event.kind === 'text' || event.kind === 'reasoning' || event.kind === 'tool_calls'
          if (event.kind === 'done' && request !== origin) event.stats.fallback_from = origin.connection.id
          yield event
        }
        return
      } catch (error) {
        const { backup } = request
        if (started || !backup || !(error instanceof AiError) || !fallbackAllowed(origin.connection, backup.connection, error.code, origin.allowed)) throw error
        if (!capable(backup.info, { images: request.messages.some(m => m.images?.length), tools: !!request.tools?.length })) throw error
        yield { kind: 'notice', data: { kind: 'fallback', from: request.connection.id, to: backup.connection.id, because: error.code } }
        request = { ...backup, ...(origin.signal ? { signal: origin.signal } : {}) }
      }
    }
  }

          prepare(r             )                                                                             {
    const conn = r.connection
    const notices           = []
    if (conn.network === 'internet' && !r.consent) throw new AiError('consent', conn.name)
    if (conn.spec.key === 'required' && !r.key) throw new AiError('unauthorized', 'no key')
    if (r.info?.images === false && r.messages.some(m => m.images?.length)) throw new AiError('no-vision')
    const removed                         = {}
    const clean = r.messages.map(m => {
      const { text, found } = redact(m.content, { code: r.code ?? false, known_only: r.known_only ?? false })
      for (const [kind, count] of Object.entries(found)) removed[kind] = (removed[kind] ?? 0) + count
      return { ...m, content: text }
    })
    if (Object.keys(removed).length) notices.push({ kind: 'secrets-removed', found: removed })
    let params = r.params ?? conn.params
    const window = conn.window ?? windowOf(r.info) ?? (conn.network === 'internet' ? undefined : UNKNOWN_LOCAL_WINDOW)
    const ceilings = [r.limits?.max_output_tokens, r.info?.max_output].filter(n => !!n)
    if (ceilings.length) params = { ...params, max_tokens: Math.min(params.max_tokens || Infinity, ...ceilings) }
    const reserve = window ? Math.min(params.max_tokens || 2048, Math.floor(window / 3)) : 0
    const ratio = this.ratios.get(ratioKey(conn, r.model))
    const fit = fitContext(clean, window, { reserve, ...(r.tools ? { tools: r.tools } : {}), ...(ratio ? { ratio } : {}) })
    if (fit.dropped || fit.shortened) notices.push({ kind: 'context-shortened', dropped: fit.dropped, shortened: fit.shortened, tokens: fit.tokens, accuracy: fit.accuracy, window })
    return { messages: fit.messages, params, tokens: fit.tokens, notices }
  }

  ;       async *run(r             )                        {
    const conn = r.connection
    const model = r.model || conn.model
    const limits = r.limits ?? {}
    if (r.signal?.aborted) throw cancelled()
    const { messages, params, tokens, notices } = this.prepare(r)
    const http = buildChat(conn, r.key, messages, {
      model, params, stream: r.stream ?? true,
      ...(r.tools ? { tools: r.tools } : {}), ...(r.schema ? { schema: r.schema } : {}), ...(r.json_mode ? { json_mode: true } : {}), ...(r.info ? { info: r.info } : {}),
    })
    http.headers = { ...r.headers, ...http.headers }
    const listed = r.info?.price_in !== undefined && r.info.price_out !== undefined ? { input: r.info.price_in, output: r.info.price_out } : undefined
    const price = r.price ?? listed
    const held = await this.keeper.reserve(limits, {
      subject: r.subject ?? 'local', provider: conn.id, paid: conn.paid, input_tokens: tokens, output_tokens: params.max_tokens || 2048, ...(price ? { price } : {}),
    })
    const stats        = { model, provider: conn.kind, queued_ms: 0, total_ms: 0, tokens_counted: false, attempts: 1 }
    const window = conn.window ?? windowOf(r.info)
    if (window) stats.context_window = window
    const answer = new Answer(tokens)
    const entered = this.clock()
    let sent = false
    let leave = () => {}
    try {
      for (const data of notices) yield { kind: 'notice', data }
      leave = await this.slots(conn, limits, r.info).take(r.signal)
      stats.queued_ms = Math.round(this.clock() - entered)
      for (;;) {
        try {
          yield* this.once(conn, http, answer, r.signal)
          break
        } catch (error) {
          if (!(error instanceof AiError)) throw error
          sent ||= !error.never_sent
          const delay = answer.first !== null || stats.attempts > (limits.retries ?? 2) ? null : retryDelay(stats.attempts - 1, error)
          // A program that is not running does not start by itself within a second.
          if (delay === null || (error.never_sent && conn.network !== 'internet')) throw error
          stats.attempts += 1
          yield { kind: 'notice', data: { kind: 'retry', because: error.code, seconds: delay } }
          await this.sleep(delay, r.signal)
        }
      }
      answer.write(stats, this.clock())
      if (answer.usage.input && !messages.some(m => m.images?.length || m.audio?.length)) this.ratios.set(ratioKey(conn, r.model), answer.usage.input / Math.max(1, estimateMessages(messages, r.tools)))
      if (!answer.text.trim() && !answer.called) throw new AiError('empty-response', stats.finish === 'length' || stats.finish === 'max_tokens' ? 'length' : '')
      yield { kind: 'done', stats }
    } finally {
      leave()
      sent ||= answer.reached
      await this.keeper.settle(held, answer.usage.input ?? (sent ? tokens : 0), answer.outputTokens(), sent)
    }
  }

  ;       async *once(conn            , http             , answer        , signal                         )                        {
    answer.started = this.clock()
    const deadline = conn.first_token_seconds * 1000
    const watch = new Watch(signal)
    watch.within(deadline)
    try {
      const response = await watch.race(this.transport.open(http, { connect_seconds: conn.connect_seconds, signal: watch.signal }))
      answer.reached = true
      const parts = response.chunks()[Symbol.asyncIterator]()
      const kind = response.headers['content-type'] ?? ''
      if (response.status < 200 || response.status >= 300 || kind.includes('application/json') || kind.includes('text/html')) {
        let body = ''
        for (let p = await watch.race(parts.next()); !p.done; p = await watch.race(parts.next())) body += p.value
        if (response.status >= 400) throw classifyHttp(response.status, body, response.headers)
        if (response.status < 200 || response.status >= 300) throw new AiError('bad-address', 'the server redirects elsewhere')
        yield* answer.whole(conn.spec.dialect, body, this.clock())
        return
      }
      const reader = new StreamReader(conn.spec.dialect)
      let seen = false
      while (!reader.finished) {
        if (answer.first !== null) watch.within(conn.idle_seconds * 1000)
        const part = await watch.race(parts.next())
        if (part.done) break
        seen ||= !!part.value.trim()
        for (const event of reader.feed(part.value)) if (answer.take(event, this.clock())) yield event
      }
      let rest
      try {
        rest = reader.end()
      } catch (cut) {
        if (!(cut instanceof Interrupted)) throw cut
        for (const event of cut.events) if (answer.take(event, this.clock())) yield event
        if (answer.first === null) throw new AiError(seen ? 'server' : 'empty-response', 'the connection closed without an answer')
        throw cut
      }
      for (const event of rest) if (answer.take(event, this.clock())) yield event
    } catch (error) {
      if (signal?.aborted) throw cancelled()
      if (watch.late) throw new AiError(answer.first === null ? 'timeout' : 'interrupted', 'no data in time')
      if (error instanceof AiError) throw error
      throw new AiError(answer.first === null ? 'server' : 'interrupted', String(error))
    } finally {
      watch.end()
    }
  }
}

const ratioKey = (conn            , model                    )         => `${conn.id}\n${model || conn.model}`

/** Collects one answer and its figures. */
class Answer {
  text = ''
          thought = ''
  called = false
  /** The server answered: the request counts, whatever came of it. */
  reached = false
  usage        = {}
          timings          = {}
          finish
  started = 0
  first                = null
          last = 0
                   estimated

  constructor(estimated        ) {
    this.estimated = estimated
  }

  /** Notes an event; returns whether the caller of the gateway should see it. */
  take(event       , now        )          {
    if (event.kind === 'usage') this.usage = event.data
    else if (event.kind === 'timings') Object.assign(this.timings, event.data)
    else if (event.kind === 'finish') this.finish = event.data.reason
    else {
      this.first ??= now
      this.last = now
      if (event.kind === 'text') this.text += event.text
      if (event.kind === 'reasoning') this.thought += event.text
      if (event.kind === 'tool_calls') this.called = true
      return true
    }
    return false
  }

  /** An answer that came in one piece, though it may have been asked for as a stream. */
  whole(dialect         , body        , now        )          {
    let data                                 = null
    try {
      data = JSON.parse(body)
    } catch {
      data = null
    }
    if (!data || !(data['error'] || data['choices'] || data['candidates'] || data['type'] === 'message')) throw new AiError('bad-address', bodyError(body)[1] || 'the answer is not a chat answer')
    const reader = new StreamReader(dialect)
    const events = reader.chunk(data)
    reader.finished = true
    return [...events, ...reader.end()].filter(e => this.take(e, now))
  }

  outputTokens()         {
    return this.usage.output || estimateTokens(this.text + this.thought)
  }

  write(stats       , now        )       {
    const output = this.outputTokens()
    stats.total_ms = Math.round(now - this.started)
    stats.tokens_counted = this.usage.output !== undefined
    stats.input_tokens = this.usage.input ?? this.estimated
    stats.output_tokens = output
    const set =                        (key   , value                      ) => {
      if (value !== undefined) stats[key] = value
    }
    set('cached_tokens', this.usage.cached ?? this.timings.cached)
    set('server_tokens_per_second', this.timings.tokens_per_second)
    set('server_prompt_per_second', this.timings.prompt_per_second)
    set('finish', this.finish)
    if (this.first !== null) {
      stats.ttft_ms = Math.round(this.first - this.started)
      // From the first token to the last. An answer that came in one piece has no such span.
      if (this.last > this.first && output > 1) stats.tokens_per_second = Math.round(((output - 1) / (this.last - this.first)) * 10000) / 10
    }
    if (stats.context_window) stats.context_used = Math.round(((stats.input_tokens + output) / stats.context_window) * 1000) / 1000
  }
}

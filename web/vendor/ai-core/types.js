/**
 * The data every part of ai-core works with. Field names are the same in the Python version and in
 * exported settings, so one contract describes both.
 */

/** Only values that are set are sent; what a provider does not accept is left out. */

/** What the server says about a model. A missing field means "not known": nothing is guessed. */

/**
 * The context that applies now. A model that is not loaded yet will be loaded with the server's own
 * setting, usually far below the maximum, so then it is not known.
 */
export const windowOf = (info                       )                     => info?.context_loaded ?? (info?.loaded === false ? undefined : info?.context_max)


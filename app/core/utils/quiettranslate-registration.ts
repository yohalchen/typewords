export function quietTranslateRegistration(query: Record<string, unknown>) {
  const { qt_state: state, qt_challenge: challenge } = query
  const valid = (value: unknown): value is string =>
    typeof value === 'string' && value.length === 43 && /^[A-Za-z0-9_-]+$/.test(value)
  return valid(state) && valid(challenge) ? { state, challenge } : null
}

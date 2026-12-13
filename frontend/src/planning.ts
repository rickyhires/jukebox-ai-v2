import type { Plan, Rule, Person, Preference } from './store'

export const parts = (plan: Plan): Rule[] =>
  !plan.require ? [] : 'all' in plan.require ? plan.require.all : [plan.require]
export function label(r: Rule): string {
  if ('all' in r) return r.all.map(label).join(' and ')
  if ('any' in r) return '(' + r.any.map(label).join(' or ') + ')'
  if ('not' in r) return 'Exclude ' + label(r.not)
  if ('job' in r) return [r.job.when, ...(r.job.titles || []), ...(r.job.employers || [])].join(' · ')
  if ('city' in r) return r.city.join(' or ')
  if ('tag' in r) return r.tag
  if ('min_months' in r) return +(r.min_months / 12).toFixed(2) + '+ years'
  return r.contact_allowed ? 'Contact allowed' : 'Contact blocked'
}
export type Vocabulary = Record<'city' | 'title' | 'employer' | 'tags', string[]>
export function proposal(brief: string, people: Person[] | Vocabulary): Plan {
  const rules: Rule[] = []
  const unique = (v: string[]) => Array.from(new Set(v.filter(Boolean)))
  // A preference must not silently become a hard skill, location or experience filter.
  const [requirements, ...preferences] = brief.split(
    /\b(?:prefer(?:red)?|prioritize|nice[ -]to[ -]have)\b\s*[:,-]?\s*/i,
  )
  const suggestions: Preference[] = []
  for (const sentence of preferences) {
    const name = sentence
      .trim()
      .replace(/^(?:people|candidates) (?:who |with )?/i, '')
      .replace(/[.!?]+$/, '')
    if (!name || suggestions.some((p) => p.name.toLowerCase() === name.toLowerCase())) continue
    const phrases = name.split(/\s*,\s*|\s+or\s+/i).filter(Boolean)
    if (phrases.length) suggestions.push({ name, strong: phrases })
  }
  const normalize = (v: string) =>
    ' ' +
    v
      .toLowerCase()
      .replace(/[,:;!?]|\.(?=\s|$)/g, ' ')
      .trim()
      .replace(/\s+/g, ' ') +
    ' '
  const text = normalize(requirements)
  const match = (v: string) => v && text.includes(normalize(v))
  const terms = Array.isArray(people)
    ? {
        city: people.map((p) => p.city),
        title: people.map((p) => p.title),
        employer: people.map((p) => p.employer),
        tags: people.flatMap((p) => p.tags),
      }
    : people
  const cities = unique(terms.city).filter(match)
  const titles = unique(terms.title).filter(match)
  const employers = unique(terms.employer).filter(match)
  const skills = unique(terms.tags).filter(match)
  const years = requirements.match(/\b(\d+(?:\.\d+)?)\+?\s*(?:total )?(?:years?|yrs?)\b/i)
  if (cities.length) rules.push({ city: cities })
  if (titles.length || employers.length)
    rules.push({
      job: {
        when: 'current',
        ...(titles.length ? { titles } : {}),
        ...(employers.length ? { employers } : {}),
      },
    })
  if (years) rules.push({ min_months: Math.round(Number(years[1]) * 12) })
  rules.push(...skills.map((tag) => ({ tag })))
  return {
    brief,
    ...(rules.length ? { require: { all: rules } } : {}),
    ...(suggestions.length ? { preferences: suggestions } : {}),
  }
}

export function booleanPlan(brief: string): Plan {
  const tokens = brief.match(/"[^"]+"|[()]|[^\s()"]+/g) || []
  if (tokens.join('').replace(/\s/g, '') !== brief.replace(/\s/g, ''))
    throw Error('Check the quotation marks.')
  let i = 0
  const op = () => tokens[i]?.toUpperCase()
  function atom(): Rule {
    if (op() === 'NOT') {
      i++
      return { not: atom() }
    }
    if (op() === '(') {
      i++
      const item = or()
      if (tokens[i++] !== ')') throw Error('Missing closing parenthesis.')
      return item
    }
    if (!op() || ['AND', 'OR', ')'].includes(op())) throw Error('Expected a skill name.')
    return { tag: tokens[i++].replaceAll('"', '') }
  }
  function and(): Rule {
    const all = [atom()]
    while (op() === 'AND') {
      i++
      all.push(atom())
    }
    return all.length > 1 ? { all } : all[0]
  }
  function or(): Rule {
    const any = [and()]
    while (op() === 'OR') {
      i++
      any.push(and())
    }
    return any.length > 1 ? { any } : any[0]
  }
  const require = or()
  if (i < tokens.length) throw Error('Use AND, OR and NOT between skills. Quote multi-word skills.')
  return { brief, require }
}

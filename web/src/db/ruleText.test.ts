import { describe, expect, it } from 'vitest'
import { ruleText } from './ruleText'

const t = (sql: string) => ruleText(sql).text

describe('ruleText', () => {
  it.each([
    ["CHECK (((powertrain <> ALL (ARRAY['BEV'::text, 'strong-hybrid'::text])) OR (COALESCE(battery_kwh, (0)::double precision) > (0)::double precision)))",
      'When powertrain is BEV or strong-hybrid, battery_kwh must be filled in and above 0.'],
    ["CHECK ((lab_cycle = ANY (ARRAY['MIDC'::text, 'WLTP'::text])))", 'lab_cycle must be one of: MIDC, WLTP.'],
    ['CHECK (((kerb_mass_kg > (0)::double precision) AND (lab_energy > (0)::double precision)))', 'kerb_mass_kg must be above 0, and lab_energy must be above 0.'],
    ['CHECK (((dqi_temporal >= 1) AND (dqi_temporal <= 5)))', 'dqi_temporal must be between 1 and 5.'],
    ['CHECK ((mass_kg >= (0)::double precision))', 'mass_kg must be at least 0.'],
    ['CHECK ((tier = ANY (ARRAY[1, 2, 3])))', 'tier must be one of: 1, 2, 3.'],
    ["CHECK (((year IS NULL) OR ((year >= 1800) AND (year <= 2100))))", 'year may be left empty; if it is given, it must be between 1800 and 2100.'],
    ["CHECK (((url IS NULL) OR (url ~ '^https?://'::text)))", 'url may be left empty; if it is given, it must be a web address starting with http:// or https://.'],
    ["CHECK ((sha256 ~ '^[0-9a-f]{64}$'::text))", 'sha256 must be a fingerprint of 64 characters (digits and the letters a to f).'],
    ["CHECK (((status = 'pending'::text) OR (decided_at IS NOT NULL)))", 'Unless status is pending, decided_at must be filled in.'],
    ["CHECK (((status = ANY (ARRAY['submitted'::text, 'checks_failed'::text, 'checks_passed'::text])) OR (decided_at IS NOT NULL)))",
      'Unless status is submitted, checks_failed or checks_passed, decided_at must be filled in.'],
    ["CHECK (((kind = 'technosphere'::text) OR (ef31_uuid IS NOT NULL) OR (category IS NOT NULL)))",
      'Unless kind is technosphere, ef31_uuid must be filled in or category must be filled in.'],
    ['CHECK (((approver IS NULL) = (approved_at IS NULL)))', 'approver and approved_at are filled in together, or both left empty.'],
    ["CHECK ((state_code ~ '^(IN|IN-[A-Z]{2}|GLO|RoW)$'::text))",
      'state_code must be IN (all India), IN- followed by two capital letters (a state), GLO (global) or RoW (rest of the world).'],
  ])('%s', (sql, words) => { expect(t(sql)).toBe(words) })

  it('shows a rule it does not understand as it is, without the type casts, and says so', () => {
    expect(ruleText('CHECK ((length(name) > (3)::integer))')).toEqual({ text: 'length(name) > 3', plain: false })
  })
})

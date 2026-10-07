#!/usr/bin/env node
// NEXT_PUBLIC values are frozen by next build. Runtime env cannot repair them.
const EXPECTED_PIXEL = '957103396186636';
function validate(env) {
  const errors = [];
  if (env.CATALOGUE_PREVIEW_BUILD === '1') return errors; // Isolated preview, never a release candidate.
  if (env.NEXT_PUBLIC_META_PIXEL_ID !== EXPECTED_PIXEL) errors.push('NEXT_PUBLIC_META_PIXEL_ID must match the CarbonCraft production Pixel');
  if (env.NEXT_PUBLIC_GA_ID !== 'G-LLXMY0GFRC') errors.push('NEXT_PUBLIC_GA_ID must match the existing CarbonCraft production GA4 property');
  return errors;
}
if (require.main === module) {
  require('@next/env').loadEnvConfig(process.cwd(), false, { info() {}, error() {} });
  const errors = validate(process.env);
  if (errors.length) { console.error('Production website build blocked: ' + errors.join('; ')); process.exitCode = 1; }
  else console.log('Website build configuration validated (values withheld).');
}
module.exports = { validate, EXPECTED_PIXEL };

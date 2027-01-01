// The workspace answers on the same address as the website, so its cookies stay out of other sites' reach.
export const onRequest = ({ request, env }) => env.CHECKER.fetch(request);

function pagePath(endpoint, page) {
  const [path, query = ''] = endpoint.split('?');
  const params = new URLSearchParams(query);
  params.set('page', String(page));
  return `${path}?${params.toString()}`;
}

export async function fetchAllPages(request, endpoint) {
  const rows = [];
  let page = 1;

  while (page <= 1000) {
    const response = await request(pagePath(endpoint, page));
    if (Array.isArray(response)) return rows.concat(response);
    if (!Array.isArray(response?.results)) {
      throw new Error('The payroll server returned an unexpected list response. Please refresh and try again.');
    }
    rows.push(...response.results);
    if (!response.next) return rows;

    const nextPage = Number(new URL(response.next, 'https://payroll.invalid').searchParams.get('page'));
    if (!Number.isInteger(nextPage) || nextPage <= page) {
      throw new Error('The payroll server returned an invalid page link. Please refresh and try again.');
    }
    page = nextPage;
  }

  throw new Error('This list has too many pages to load at once. Please contact support.');
}

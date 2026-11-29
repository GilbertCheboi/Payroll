import API from './api';
import { fetchAllPages } from './pagination.mjs';
export async function loadCollection(path) {
  return { data: await fetchAllPages(async endpoint => (await API.get(endpoint)).data, path) };
}

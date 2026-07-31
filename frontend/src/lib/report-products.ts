import { apiRequest } from "@/lib/api";
import type { Product } from "@/lib/types";

type ProductPage = {
  count?: number;
  results: Product[];
};

export async function loadAllProductOptions(includeInactive = true): Promise<Product[]> {
  const pageSize = 200;
  const products: Product[] = [];
  let page = 1;

  while (true) {
    const response = await apiRequest<Product[] | ProductPage>(
      `/products?page=${page}&page_size=${pageSize}&include_inactive=${includeInactive}`,
    );
    if (Array.isArray(response)) {
      return response;
    }

    products.push(...response.results);
    if (
      response.results.length < pageSize ||
      (response.count !== undefined && products.length >= response.count)
    ) {
      return products;
    }
    page += 1;
  }
}

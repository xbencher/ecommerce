import { redirect } from "next/navigation";

export default function CatalogIndex(): never {
  redirect("/catalog/products");
}

import Image from "next/image";
import { useState } from "react";
import { ChevronRight, Search } from "lucide-react";
import { money, type Workspace } from "./data";
import { GuideSearch } from "./citations";

export function Resources({ data, page }: { data: Workspace; page: string }) {
  const [query, setQuery] = useState("");
  const match = (value: string) =>
    value.toLowerCase().includes(query.toLowerCase().trim());
  const inventory = page === "Inventory";
  const sku = query.trim().toUpperCase();
  const exactPart =
    inventory &&
    Object.hasOwn(data.inventory, sku) &&
    !data.products.some((p) => p.sku === sku);
  const parts = data.products
    .flatMap((product) => {
      const listed = product.parts.map((part) => ({ part, product }));
      if (!inventory) return listed;
      for (const alt of data.substitutes) {
        if (product.parts.some((p) => p.sku === alt.original)) {
          listed.push({
            product,
            part: {
              ...alt,
              step: alt.fit,
              name: alt.name + " · fits " + alt.original,
            },
          });
        }
      }
      listed.push({
        product,
        part: {
          name: "Whole unit",
          sku: product.sku,
          cost: product.replacement_cost,
          step: "",
        },
      });
      return listed;
    })
    .filter(({ part, product }) =>
      exactPart
        ? part.sku === sku
        : match(
            [product.name, product.sku, part.name, part.sku, part.step].join(
              " ",
            ),
          ),
    );
  const policies = data.policies.filter((p) => match(p.title + p.text + p.ref));
  return (
    <main className="resource">
      <div className="line">
        <h1>{page}</h1>
        <label className="search">
          <Search />
          <input
            aria-label={
              inventory ? "Search inventory" : "Filter reference list"
            }
            placeholder={
              inventory ? "Search parts..." : "Filter reference list..."
            }
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
      </div>
      {inventory ? (
        <section className="panel table">
          <div className="stock-row heading">
            <span>Product</span>
            <span>Component</span>
            <span>Cost</span>
            <span>Available</span>
          </div>
          {parts.map(({ part, product }) => (
            <div className="stock-row" key={part.sku}>
              <div className="stock-product">
                <Image
                  className="thumb"
                  width={46}
                  height={46}
                  src={"/products/" + product.image + ".webp"}
                  alt=""
                />
                <div>
                  {product.name}
                  <small>{product.sku}</small>
                </div>
              </div>
              <div>
                {part.name}
                <small>{part.sku}</small>
              </div>
              <div>{money(part.cost)}</div>
              <strong className={data.inventory[part.sku] ? "success" : "warn"}>
                {data.inventory[part.sku] || "Out"}
              </strong>
            </div>
          ))}
          {!parts.length && <p>No matching parts.</p>}
        </section>
      ) : (
        <>
          <GuideSearch products={data.products} />
          <section className="panel">
            <h2>Warranty policy</h2>
            {policies.map((p) => (
              <article key={p.ref}>
                <strong>
                  {p.ref} · {p.title}
                </strong>
                <p>{p.text}</p>
              </article>
            ))}
            {!policies.length && <p>No matching policies.</p>}
          </section>
          <section className="panel">
            <h2>Assembly guides</h2>
            {parts.map(({ product, part }) => (
              <details key={part.sku}>
                <summary>
                  {product.name} · {part.name}
                  <ChevronRight className="arrow" />
                </summary>
                <p>
                  {part.sku} · {part.step}
                </p>
              </details>
            ))}
            {!parts.length && <p>No matching guides.</p>}
          </section>
        </>
      )}
    </main>
  );
}

import { useQuery } from "@tanstack/react-query";
import { MasterDataPage } from "../../components/MasterDataPage";
import { models, variants } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function VariantsPage() {
  const { data: modelOpts } = useQuery({ queryKey: ["models-all"], queryFn: () => models.list({ page_size: 500 }) });
  const modelName = (id) => modelOpts?.items.find((m) => m.model_id === id)?.model_name || `#${id}`;

  return (
    <MasterDataPage
      resourceKey="variants"
      resource={variants}
      title="Product Variants"
      description="Specific storage/color combinations you stock, e.g. Samsung S25 4/128 Black. Each gets a short Code your Ordering team can write instead of the full Model/Variant/Color."
      idField="variant_id"
      searchPlaceholder="Search model name, variant spec, color, or code..."
      writeRoles={CAN_WRITE_MASTER}
      multiValueField="color"
      columns={[
        { key: "model_id", header: "Model", render: (r) => modelName(r.model_id) },
        { key: "variant_spec", header: "Variant" },
        { key: "color", header: "Color" },
        { key: "sku", header: "Code" },
      ]}
      fields={[
        {
          name: "model_id",
          label: "Model",
          type: "searchable",
          required: true,
          resourceKey: "models",
          placeholder: "Search brand or model name...",
          optionsFrom: { resource: models, valueKey: "model_id", labelKey: "model_name" },
        },
        { name: "variant_spec", label: "Variant (e.g. 4/128)", required: true },
        {
          name: "color",
          label: "Color(s)",
          required: true,
          placeholder: "e.g. Black, White, Teal",
          hint: "List more than one color separated by commas to add them all at once, same Model/Variant/Code settings for each - e.g. \"Black, White, Teal\" creates 3 variants.",
        },
        {
          name: "sku",
          label: "Code",
          hint: "Leave blank to auto-generate one per color from the brand/model/variant/color, e.g. \"SAM-G37P-128G-BLK\" - typing your own Code here only works for a single color, since every variant created at once would otherwise collide on the same Code.",
        },
      ]}
    />
  );
}

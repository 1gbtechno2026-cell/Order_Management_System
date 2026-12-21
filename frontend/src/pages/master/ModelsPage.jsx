import { useQuery } from "@tanstack/react-query";
import { MasterDataPage } from "../../components/MasterDataPage";
import { brands, models } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function ModelsPage() {
  const { data: brandOpts } = useQuery({ queryKey: ["brands-all"], queryFn: () => brands.list({ page_size: 200 }) });
  const brandName = (id) => brandOpts?.items.find((b) => b.brand_id === id)?.brand_name || `#${id}`;

  return (
    <MasterDataPage
      resourceKey="models"
      resource={models}
      title="Models"
      description="Product models, associated with a brand, e.g. iPhone 15 under Apple."
      idField="model_id"
      searchPlaceholder="Search brand, model name, or code..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[
        { key: "brand_id", header: "Brand", render: (r) => brandName(r.brand_id) },
        { key: "model_name", header: "Model Name" },
        { key: "model_code", header: "Model Code" },
        { key: "os", header: "OS" },
        { key: "product_type", header: "Product Type" },
      ]}
      fields={[
        { name: "brand_id", label: "Brand", type: "select", required: true, optionsFrom: { resource: brands, valueKey: "brand_id", labelKey: "brand_name" } },
        { name: "model_name", label: "Model Name", required: true },
        { name: "model_code", label: "Model Code", hint: "Leave blank to auto-generate one from Brand/Model, e.g. \"MOT-G37P\"." },
        { name: "os", label: "OS" },
        { name: "product_type", label: "Product Type" },
      ]}
    />
  );
}

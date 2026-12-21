import { MasterDataPage } from "../../components/MasterDataPage";
import { brands } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function BrandsPage() {
  return (
    <MasterDataPage
      resourceKey="brands"
      resource={brands}
      title="Brands"
      description="Product brands, e.g. Apple, Samsung, OPPO, Realme."
      idField="brand_id"
      searchPlaceholder="Search brand name..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[{ key: "brand_name", header: "Brand Name" }]}
      fields={[{ name: "brand_name", label: "Brand Name", required: true }]}
    />
  );
}

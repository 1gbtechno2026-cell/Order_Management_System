import { MasterDataPage } from "../../components/MasterDataPage";
import { platforms } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function PlatformsPage() {
  return (
    <MasterDataPage
      resourceKey="platforms"
      resource={platforms}
      title="Platforms"
      description="Where products are ordered from: Flipkart, Amazon, OPPO, Realme, Swiggy, and more."
      idField="platform_id"
      searchPlaceholder="Search platform name..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[{ key: "platform_name", header: "Platform Name" }]}
      fields={[{ name: "platform_name", label: "Platform Name", required: true }]}
    />
  );
}

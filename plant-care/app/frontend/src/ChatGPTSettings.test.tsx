import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatGPTSettings } from "./ChatGPTSettings";
import { getSharing, saveSharing, ApiError } from "./api";
import type { ChatGPTSharing } from "./types";

vi.mock("./api", async importOriginal => ({
  ...await importOriginal<typeof import("./api")>(),
  getSharing: vi.fn(),
  saveSharing: vi.fn(),
}));
const ready: ChatGPTSharing = {
  state: "ready", account: "user@example.org", expires: "2027-12-10T10:30:00Z",
  last_access: null, revision: "r1", plants: [{ name: "Fern", alias: "plant1", shared: false }],
};
const shared: ChatGPTSharing = {
  ...ready, state: "sharing", revision: "r2", plants: ready.plants.map(plant => ({ ...plant, shared: true })),
};
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it("explains setup when disabled without offering account edits", async () => {
  vi.mocked(getSharing).mockResolvedValue({ ...ready, state: "disabled", account: null, revision: null, plants: [] });
  render(<ChatGPTSettings />);
  fireEvent.click(await screen.findByText("How to set up sharing"));
  expect(screen.getByText(/Read-only ChatGPT access/)).toBeVisible();
  expect(screen.queryByRole("checkbox")).toBeNull();
});

it("requires explicit save and confirmation to revoke, without inventing activity", async () => {
  vi.mocked(getSharing).mockResolvedValue(ready);
  vi.mocked(saveSharing).mockResolvedValueOnce(shared).mockResolvedValueOnce(ready);
  render(<ChatGPTSettings />);
  fireEvent.click(await screen.findByRole("checkbox"));
  expect(saveSharing).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Save sharing"));
  expect(await screen.findByText("Sharing saved.")).toBeVisible();
  expect(saveSharing).toHaveBeenCalledWith("r1", ["plant1"]);
  expect(screen.getByText("No requests yet")).toBeVisible();
  fireEvent.click(screen.getByText("Revoke access"));
  fireEvent.click(screen.getByText("Cancel"));
  expect(saveSharing).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Revoke access"));
  fireEvent.click(screen.getByText("Stop sharing now"));
  expect(await screen.findByText("PlantCare access revoked.")).toBeVisible();
  expect(saveSharing).toHaveBeenCalledWith("r2", []);
  expect(screen.getByRole("checkbox")).not.toBeChecked();
});

it("preserves the draft on conflicts and asks before discarding it", async () => {
  vi.mocked(getSharing).mockResolvedValue(ready);
  vi.mocked(saveSharing).mockRejectedValue(new ApiError(409, "changed"));
  const { rerender } = render(<ChatGPTSettings />);
  fireEvent.click(await screen.findByRole("checkbox"));
  rerender(<ChatGPTSettings refreshKey={null} />);
  expect(getSharing).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText("Save sharing"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Permissions changed");
  expect(screen.getByText("Save sharing")).toBeDisabled();
  const discard = vi.spyOn(window, "confirm").mockReturnValue(false);
  fireEvent.click(screen.getByLabelText("Refresh ChatGPT access"));
  expect(screen.getByRole("checkbox")).toBeChecked();
  expect(discard).toHaveBeenCalled();
  discard.mockRestore();
});

it("keeps the last known access visible on a failed refresh", async () => {
  vi.mocked(getSharing).mockResolvedValueOnce(shared).mockRejectedValueOnce(new Error());
  render(<ChatGPTSettings />);
  await screen.findByText("Read-only sharing");
  fireEvent.click(screen.getByLabelText("Refresh ChatGPT access"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not check access");
  expect(screen.getByRole("checkbox")).toBeChecked();
});

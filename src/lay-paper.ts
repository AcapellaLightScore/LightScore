/**
 * The paper and the reliefs worked out of it (D56) on the pages around the app: sign-in, invitation,
 * "not found" and the administration. The app itself lays its own (main.ts). Loaded after the page
 * stands, so these pages keep their small first load; until then the ground is plain.
 */
export async function layPaper() {
  try {
    const [{ initPaper }, { initPrintMaterial }] = await Promise.all([import('./paper'), import('./printMaterial')]);
    initPaper();
    initPrintMaterial();
  } catch (error) {
    // Only looks: whoever wants to sign in can do so on plain ground.
    console.warn('The paper could not be laid.', error);
  }
}

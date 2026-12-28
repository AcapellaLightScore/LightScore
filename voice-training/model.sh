# Sourced by serve.sh, sing.sh and setup_mac.sh: sets MODEL to the voice model's folder, fetching it from
# the private Hugging Face bucket the first time (about 400 MB). Without it (no network, no access) an
# older one that is there sings on. To move to another model: change VOICES, the one before goes to BEFORE.
VOICES=voices-v3
BEFORE=voices-v2
MODEL="$LOCAL/models/$VOICES"
if [ ! -f "$MODEL/.complete" ]; then
  echo "Fetching the voices ($VOICES, about 400 MB, once) ..."
  mkdir -p "$MODEL"
  if hf buckets sync "hf://buckets/Emanorick93/lightscore-stimme/$VOICES/onnx" "$MODEL" \
      && ls "$MODEL"/acoustic/*.onnx "$MODEL"/variance/*.variance.onnx >/dev/null 2>&1; then
    touch "$MODEL/.complete"
  elif [ -f "$LOCAL/models/$BEFORE/.complete" ]; then
    echo "Not fetched: singing with the voices from before ($BEFORE); tried again at the next start."
    MODEL="$LOCAL/models/$BEFORE"
  elif ls "$LOCAL"/models/onnx/acoustic/*.onnx >/dev/null 2>&1; then
    echo "Not fetched: singing with the voice from before; tried again at the next start."
    MODEL="$LOCAL/models/onnx"
  else
    echo "The voices could not be fetched: is this computer logged in to Hugging Face (hf auth login)?"
    exit 1
  fi
fi

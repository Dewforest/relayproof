"""Classify with one token of local model output per decision."""

import os
from pathlib import Path
import time

from .cases import EXAMPLES


class Judge:
    def __init__(self, model_dir):
        if not Path(model_dir).is_dir():
            raise ValueError("Provide local weights. No weights are downloaded by this tool.")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        from mlx_lm import load
        self.model, self.tok = load(str(Path(model_dir).resolve()))

    def choose(self, question, choices):
        import mlx.core as mx
        keys = list(choices)
        opts = [chr(65 + i) for i in range(len(keys))]
        prompt = question + "\n" + "\n".join(
            f"{o}. {choices[key]}" for o, key in zip(opts, keys)
        ) + "\nAnswer with one letter only."
        start = time.monotonic_ns()
        ids = self.tok.apply_chat_template(
            [{"role": "user", "content": prompt}], tokenize=True,
            add_generation_prompt=True, return_dict=False,
        )
        labels = [self.tok.encode(o, add_special_tokens=False) for o in opts]
        if not all(len(seq) == 1 for seq in labels):
            raise ValueError("Answer letters must be one token")
        logits = self.model(mx.array([ids]))[0, -1]
        scores = mx.softmax(logits[mx.array([seq[0] for seq in labels])].astype(mx.float32)).tolist()
        i = max(range(len(scores)), key=scores.__getitem__)
        return dict(prompt=prompt, choice=keys[i], symbol=opts[i], scores=dict(zip(keys, scores)),
                    input_tokens=len(ids), output_tokens=1, ms=(time.monotonic_ns() - start) // 1_000_000)

    def triage(self, text):
        return self.choose(
            f"Which CSV test should a support engineer run first? Report: {text}",
            dict(zip(EXAMPLES, ["Quoted comma", "Empty cell", "Escaped double quote", "Embedded newline"])),
        )

    def release(self, rule, smoke, replay):
        def status(run):
            return "MISSING" if run is None else "PASSED" if run["passed"] else "FAILED"
        return self.choose(
            f"{rule}\nOrdinary smoke test: {status(smoke)}. Customer replay: {status(replay)}. "
            "Which rule matches the results?",
            {"hold": "Hold because at least one test FAILED.",
             "review": "Review because smoke PASSED and replay is MISSING.",
             "stage": "Stage because both smoke and replay PASSED."},
        )

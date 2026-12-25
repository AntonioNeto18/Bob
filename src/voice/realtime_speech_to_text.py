import importlib.util
import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np


def register_cuda_libraries() -> None:
    """Deixa o Windows achar o cuBLAS e o cuDNN dos pacotes nvidia-* do pip (o Whisper na GPU precisa)."""
    for package in ("nvidia.cublas", "nvidia.cudnn", "nvidia.cuda_nvrtc"):
        try:
            spec: Any = importlib.util.find_spec(package)
        except ModuleNotFoundError:
            continue  # nenhum pacote nvidia instalado: roda na CPU
        if spec is None or not spec.submodule_search_locations:
            continue
        folder: Path = Path(list(spec.submodule_search_locations)[0]) / "bin"
        if not folder.is_dir():
            continue
        os.add_dll_directory(str(folder))
        # O ctranslate2 carrega as DLLs só na hora de usar, pelo PATH
        if str(folder) not in os.environ.get("PATH", ""):
            os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")


def whisper_language(language: str) -> str:
    """Converte o idioma da config para o do Whisper: "pt-BR" vira "pt"."""
    return language.split("-")[0].strip().lower()


class RealtimeSpeechToText:
    """Escuta pelo microfone com o RealtimeSTT e transcreve com o Whisper no próprio PC. Sem Qt.

    O RealtimeSTT detecta quando você começa e para de falar (VAD) e, enquanto você fala,
    um modelo menor vai mostrando o texto parcial. O áudio não sai do computador.
    Os modelos rodam neste processo, na GPU se der (cuBLAS/cuDNN do pip), senão na CPU.
    """

    PARTIAL_MODEL: str = "tiny"  # o do texto parcial: rápido, porque roda várias vezes por frase

    def __init__(self, language: str = "pt-BR", model: str = "small", device_index: int | None = None,
                 pause_threshold: float = 0.8, use_microphone: bool = True) -> None:
        """Escolhe idioma, modelo do Whisper, microfone e o silêncio que encerra a frase."""
        self.language: str = language
        self.model: str = model
        self.device_index: int | None = device_index  # None = microfone padrão do Windows
        self.pause_threshold: float = pause_threshold
        self.use_microphone: bool = use_microphone  # False: o áudio chega por feed_audio (testes)
        self.device: str = ""  # "cuda" ou "cpu", definido ao carregar os modelos
        self._recorder: Any = None
        self._active: bool = False
        self._generation: int = 0  # muda a cada stop(): um start() que ainda carregava desiste

    @property
    def is_listening(self) -> bool:
        """Diz se a escuta contínua está ligada."""
        return self._active

    def start(self, on_text: Callable[[str], None], on_error: Callable[[str], None] | None = None,
              on_partial: Callable[[str], None] | None = None) -> None:
        """Carrega os modelos (demora uns segundos) e começa a escutar numa thread própria."""
        # Bloqueia enquanto carrega: chame fora da thread de quem decide. Erros de carga sobem
        # como exceção; os avisos depois disso chegam na thread de escuta.
        if self._active:
            return
        generation: int = self._generation
        final_model: Any
        partial_model: Any
        final_model, partial_model = self._load_models()
        if generation != self._generation:
            return  # stop() enquanto carregava: nem liga o microfone
        recorder: Any = self._create_recorder(final_model, partial_model, on_partial)
        if generation != self._generation:
            self._close(recorder)
            return
        self._recorder = recorder
        self._active = True
        threading.Thread(target=self._listen, args=(self._recorder, on_text, on_error),
                         name="listen", daemon=True).start()

    def stop(self) -> None:
        """Para a escuta; o encerramento do RealtimeSTT termina noutra thread, sem travar quem chamou."""
        self._generation += 1
        self._active = False
        recorder: Any = self._recorder
        self._recorder = None
        if recorder is not None:
            # Não é daemon de propósito: ao sair do app, o Python espera o RealtimeSTT fechar o processo
            # que lê o microfone (senão ele ficaria aberto e o app não terminaria)
            threading.Thread(target=self._close, args=(recorder,), name="listen-stop").start()

    def feed_audio(self, pcm: bytes, sample_rate: int = 16000) -> None:
        """Entrega áudio PCM 16 bits mono no lugar do microfone (com use_microphone=False)."""
        if self._recorder is not None:
            self._recorder.feed_audio(pcm, original_sample_rate=sample_rate)

    # --- Interno -------------------------------------------------------------

    def _load_models(self) -> tuple[Any, Any]:
        """Carrega o modelo da frase final e o do texto parcial, na GPU ou, se falhar, na CPU."""
        register_cuda_libraries()
        try:
            models: tuple[Any, Any] = self._load_models_on("cuda", "float16")
            self.device = "cuda"
            return models
        except Exception as e:  # sem placa NVIDIA, sem as DLLs do CUDA, pouca memória...
            print(f"[escuta] Whisper na GPU não deu ({type(e).__name__}: {e}). Usando a CPU.")
        models = self._load_models_on("cpu", "int8")
        self.device = "cpu"
        return models

    def _load_models_on(self, device: str, compute_type: str) -> tuple[Any, Any]:
        """Cria os dois modelos num dispositivo e faz uma transcrição de aquecimento."""
        from RealtimeSTT.transcription_engines.base import TranscriptionEngineConfig
        from RealtimeSTT.transcription_engines.factory import create_transcription_engine

        def load(model: str, beam_size: int) -> Any:
            """Cria um modelo do Whisper pelo adaptador do próprio RealtimeSTT."""
            return create_transcription_engine("faster_whisper", TranscriptionEngineConfig(
                model=model, device=device, compute_type=compute_type, beam_size=beam_size))

        final_model: Any = load(self.model, 5)
        partial_model: Any = load(self.PARTIAL_MODEL, 3)
        silence: np.ndarray[Any, np.dtype[np.float32]] = np.zeros(16000, dtype=np.float32)
        language: str = whisper_language(self.language)
        # A primeira transcrição na GPU leva ~3 s (prepara os kernels): melhor agora do que na sua frase
        final_model.transcribe(silence, language=language)
        partial_model.transcribe(silence, language=language)
        return final_model, partial_model

    def _create_recorder(self, final_model: Any, partial_model: Any,
                         on_partial: Callable[[str], None] | None) -> Any:
        """Cria o gravador do RealtimeSTT usando os modelos já carregados."""
        from RealtimeSTT import AudioToTextRecorder

        def partial(text: str) -> None:
            """Repassa o texto parcial, ignorando o vazio."""
            text = text.strip()
            if text and on_partial is not None:
                on_partial(text)

        return AudioToTextRecorder(
            transcription_executor=final_model,
            realtime_transcription_executor=partial_model,
            language=whisper_language(self.language),
            input_device_index=self.device_index,
            use_microphone=self.use_microphone,
            enable_realtime_transcription=on_partial is not None,
            on_realtime_transcription_stabilized=partial,
            post_speech_silence_duration=self.pause_threshold,
            spinner=False,
            no_log_file=True,          # senão ele grava um realtimesst.log na pasta atual
            level=logging.ERROR,
        )

    def _listen(self, recorder: Any, on_text: Callable[[str], None],
                on_error: Callable[[str], None] | None) -> None:
        """Pega uma frase por vez até a escuta ser desligada."""
        while self._active and recorder is self._recorder:
            try:
                text: str = str(recorder.text() or "").strip()
            except Exception as e:
                if not (self._active and recorder is self._recorder):
                    return  # desligada no meio da espera: não é erro
                self._active = False
                if on_error is not None:
                    on_error(f"Falha na escuta: {type(e).__name__}: {e}")
                return
            if text and self._active and recorder is self._recorder:
                on_text(text)

    @staticmethod
    def _close(recorder: Any) -> None:
        """Encerra o gravador, ignorando erros de quem já estava parando."""
        try:
            recorder.abort()
        except Exception:
            pass
        try:
            recorder.shutdown()
        except Exception as e:
            print(f"[escuta] Erro ao encerrar o RealtimeSTT: {type(e).__name__}: {e}")

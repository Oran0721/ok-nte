"""One-off launcher capture. Never replace the executor's game capture method."""

from datetime import datetime, timezone
from pathlib import Path
from threading import Thread

import cv2
from ok import FinishedException, TaskDisabledException


def _grab(window, backend):
    if backend == 'WGC':
        from ok.device.capture_methods.windows_graphics import WindowsGraphicsCaptureMethod
        from ok.util.window import windows_graphics_available

        if not windows_graphics_available():
            raise RuntimeError('WGC unavailable')
        capture = WindowsGraphicsCaptureMethod(window)
        try:
            return capture.get_frame_for_probe(2.5)
        finally:
            capture.close()

    from ok.device.capture_methods.bitblt import BitBltCaptureMethod
    from ok.device.capture_methods.bitblt_utils import capture_by_bitblt, composite_hwnds, get_crop_point

    # The framework's render_full flag is shared with the active capture.
    # Request RenderFull explicitly, without changing that flag.
    capture = BitBltCaptureMethod(window)
    try:
        x, y = window.real_x_offset, window.real_y_offset
        if not (x or y):
            x, y = get_crop_point(window.window_width, window.window_height, window.width, window.height)
        frame = capture_by_bitblt(capture, window.hwnd, window.real_width or window.width,
                                  window.real_height or window.height, x, y, True)
        return composite_hwnds(frame, window, capture.contexts, True)
    finally:
        capture.close()


class LauncherProbe:
    def __init__(self, task):
        self.task = task
        self.folder = Path(__file__).resolve().parents[2] / 'logs' / 'launcher_diagnostics'
        self.prefix = datetime.now(timezone.utc).astimezone().strftime('%Y%m%d-%H%M%S-%f')
        self.worker = None
        self.attempts = 0
        self.missing_since = None
        self.next_probe = 0

    def _save(self, stage, backend, frame):
        if frame is None:
            self.task.log_warning(f'Launcher {stage} {backend}: no frame')
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f'{self.prefix}-{stage}-{backend}.png'
            ok, data = cv2.imencode('.png', frame[:, :, :3])
            if not ok:
                raise ValueError('PNG encoding failed')
            path.write_bytes(data.tobytes())
            self.task.log_info(f'Launcher {stage} {backend}: {frame.shape} saved {path}')
        except Exception as exc:
            self.task.log_warning(f'Launcher screenshot failed: {exc}')

    def _scores(self, frame, backend):
        if frame is None:
            return
        from src.Labels import Labels

        scores = {}
        for label in (Labels.launcher_start, Labels.launcher_update):
            try:
                match = self.task.find_one(label, frame=frame, threshold=0.01,
                                           horizontal_variance=0.1, vertical_variance=0.1)
                scores[label.name] = getattr(match, 'confidence', None)
            except (FinishedException, TaskDisabledException):
                raise
            except Exception as exc:
                scores[label.name] = str(exc)
        self.task.log_info(f'Launcher diagnostics {backend}: scores={scores}')

    def _alternate(self, window, backend):
        # PrintWindow can block on a hung launcher. Never queue additional
        # requests while the previous worker still owns its capture objects.
        if self.worker is not None and self.worker.is_alive():
            raise TimeoutError('previous probe still busy')
        result = []

        def run():
            try:
                import pythoncom
                pythoncom.CoInitialize()
                try:
                    result.append(_grab(window, backend))
                finally:
                    pythoncom.CoUninitialize()
            except Exception as error:
                result.append(error)

        self.worker = Thread(target=run, daemon=True, name='LauncherCaptureProbe')
        self.worker.start()
        self.worker.join(4)
        if self.worker.is_alive() or not result:
            raise TimeoutError('capture probe timed out')
        if isinstance(result[0], Exception):
            raise result[0]
        return result[0]

    def check(self, frame, missing, final=False):
        now = self.task.clock.now()
        if not final:
            if not missing:
                self.missing_since = None
                return None
            if self.missing_since is None:
                self.missing_since = now
            if now - self.missing_since < 10 or now < self.next_probe or self.attempts >= 3:
                return None
            self.attempts += 1
            self.next_probe = now + 15
        stage = 'timeout' if final else f'probe{self.attempts}'
        try:
            manager = self.task.executor.device_manager
            method = manager.capture_method
            name = type(method).__name__
            self._save(stage, name, frame)
            window = manager.hwnd_window
            hwnd = window.hwnd
            self.task.log_warning(f'Launcher {stage}: hwnd={hwnd}, size={window.width}x{window.height}, '
                                  f'capture={name}, missing={missing}, probes={self.attempts}')
            self._scores(frame, name)
            if final or not hwnd:
                return None
            from ok.device.capture_methods.windows_graphics import WindowsGraphicsCaptureMethod
            backend = 'BitBlt_RenderFull' if isinstance(method, WindowsGraphicsCaptureMethod) else 'WGC'
            other = self._alternate(window, backend)
            self._save(stage, backend, other)
            if other is None or window.hwnd != hwnd or manager.hwnd_window is not window:
                return None
            if other.shape[:2] != (window.height, window.width):
                self.task.log_warning('Launcher probe size mismatch, skip click')
                return None
            other = other[:, :, :3].copy()
            self._scores(other, backend)
            button = self.task._find_launcher_button(frame=other)
            ready = self.task._launcher_button_ready(frame=other)
            self.task.log_info(f'Launcher probe {backend}: button={button}, ready={ready}')
            if button and ready:
                return hwnd, button, other
        except (FinishedException, TaskDisabledException):
            raise
        except Exception as exc:
            self.task.log_warning(f'Launcher {stage} failed: {exc}')
        return None

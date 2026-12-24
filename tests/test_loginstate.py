"""测试案例组 8：登录/加载状态预检（loginstate + live 前置检查）。

验证核心承诺：未登录 EDA 账号时 ``live`` 不再导出一堆空文件，
而是快速失败（退出码 3）并给出可操作的登录指引。
"""
import contextlib
import os
import sys
import unittest
from unittest.mock import patch

import eprj3_doctor.cli as cli
from eprj3_doctor.cli_bridge import LCedaBridge

from ._helper import FIXTURES
from .test_cli_bridge import MOCK
from .test_live import mock_bridge_class

MOCK_ENV = {"MOCK_NOT_LOGGED_IN": "1"}


class TestLoginState(unittest.TestCase):
    def test_bridge_check_state_loaded(self) -> None:
        class MockBridge(LCedaBridge):
            def _cmd(self, args):
                return [sys.executable, str(MOCK), *args]
        bridge = MockBridge(executable="mock", timeout=10)
        with bridge.session() as sid:
            state = bridge.check_state(sid)
        self.assertTrue(state["loaded"])
        self.assertTrue(state["hasProject"])

    def test_bridge_check_state_not_logged_in(self) -> None:
        class MockBridge(LCedaBridge):
            def _cmd(self, args):
                return [sys.executable, str(MOCK), *args]
        bridge = MockBridge(executable="mock", timeout=10)
        with patch.dict(os.environ, MOCK_ENV), bridge.session() as sid:
            state = bridge.check_state(sid)
        self.assertFalse(state["loaded"])
        self.assertFalse(state["hasWorkspace"])

    def test_cli_loginstate_ok_exit_0(self) -> None:
        eprj3 = FIXTURES / "good_project" / "prompt-badge.eprj3"
        with patch.object(cli, "LCedaBridge", mock_bridge_class()):
            code = cli.main(["loginstate", str(eprj3)])
        self.assertEqual(code, 0)

    def test_cli_loginstate_not_logged_in_exit_3(self) -> None:
        eprj3 = FIXTURES / "good_project" / "prompt-badge.eprj3"
        # ExitStack 而非括号多上下文 with：后者是 Python 3.10+ 语法，
        # CI 矩阵含 3.9（requires-python >=3.9）
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, MOCK_ENV))
            stack.enter_context(patch.object(cli, "LCedaBridge", mock_bridge_class()))
            code = cli.main(["loginstate", str(eprj3)])
        self.assertEqual(code, 3)

    def test_cli_live_not_logged_in_exit_3(self) -> None:
        """未登录时 live 必须快速失败（3），而不是导出空文件。"""
        eprj3 = FIXTURES / "good_project" / "prompt-badge.eprj3"
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, MOCK_ENV))
            stack.enter_context(patch.object(cli, "LCedaBridge", mock_bridge_class()))
            code = cli.main(["live", str(eprj3)])
        self.assertEqual(code, 3)

    def test_cli_live_logged_in_still_works(self) -> None:
        """登录态下 live 全流程不受预检影响。"""
        eprj3 = FIXTURES / "good_project" / "prompt-badge.eprj3"
        import tempfile
        with contextlib.ExitStack() as stack:
            td = stack.enter_context(tempfile.TemporaryDirectory())
            stack.enter_context(patch.object(cli, "LCedaBridge", mock_bridge_class()))
            code = cli.main(["live", str(eprj3), "-o", td])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()

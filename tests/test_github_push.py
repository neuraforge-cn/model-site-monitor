"""打包类 Web 工程发布时不推送 GitHub。"""

import unittest

from model_site_monitor.core.webapp import skips_github_push


class GithubPushTests(unittest.TestCase):
    def test_packaged_runtimes_skip_push(self):
        for runtime in ("node", "go", "java", "NODE"):
            self.assertTrue(skips_github_push(runtime), runtime)

    def test_static_and_python_keep_push(self):
        self.assertFalse(skips_github_push("python"))
        self.assertFalse(skips_github_push(""))

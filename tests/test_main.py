import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from scripts.main import (
    EnvironmentConfig,
    ProxyConfig,
    WorkspaceTool,
    get_domino_host,
    get_target_directory,
)


class TestProxyConfig:
    def test_proxy_config_defaults(self):
        config = ProxyConfig(port=8080)
        assert config.port == 8080
        assert config.internalPath is None
        assert config.requireSubdomain is False
        assert config.rewrite is False

    def test_proxy_config_all_fields(self):
        config = ProxyConfig(
            port=3000,
            internalPath="/app",
            requireSubdomain=True,
            rewrite=True,
        )
        assert config.port == 3000
        assert config.internalPath == "/app"
        assert config.requireSubdomain is True
        assert config.rewrite is True


class TestWorkspaceTool:
    def test_workspace_tool_minimal(self):
        tool = WorkspaceTool(
            title="VS Code",
            iconUrl="https://example.com/icon.png",
            startScripts=["/start.sh"],
        )
        assert tool.title == "VS Code"
        assert tool.iconUrl == "https://example.com/icon.png"
        assert tool.startScripts == ["/start.sh"]
        assert tool.supportedFileExtensions == []
        assert tool.proxyConfig is None

    def test_workspace_tool_with_proxy(self):
        proxy = ProxyConfig(port=8080)
        tool = WorkspaceTool(
            title="JupyterLab",
            iconUrl="https://example.com/jupyter.png",
            startScripts=["/start-jupyter.sh"],
            supportedFileExtensions=[".ipynb", ".py"],
            proxyConfig=proxy,
        )
        assert tool.supportedFileExtensions == [".ipynb", ".py"]
        assert tool.proxyConfig is not None
        assert tool.proxyConfig.port == 8080


class TestGetDominoHost:
    def test_get_domino_host_with_https(self):
        with patch.dict(os.environ, {"DOMINO_URL": "https://domino.example.com"}):
            host = get_domino_host()
            assert host == "https://domino.example.com/"

    def test_get_domino_host_without_scheme(self):
        with patch.dict(os.environ, {"DOMINO_URL": "domino.example.com"}):
            host = get_domino_host()
            assert host == "https://domino.example.com/"

    def test_get_domino_host_with_http_upgrades_to_https(self):
        with patch.dict(os.environ, {"DOMINO_URL": "http://domino.example.com"}):
            host = get_domino_host()
            assert host == "https://domino.example.com/"

    def test_get_domino_host_with_trailing_slash(self):
        with patch.dict(os.environ, {"DOMINO_URL": "https://domino.example.com/"}):
            host = get_domino_host()
            assert host == "https://domino.example.com/"

    def test_get_domino_host_missing_env_var(self):
        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop("DOMINO_URL", None)
            with pytest.raises(SystemExit) as exc_info:
                get_domino_host()
            assert exc_info.value.code == 1


class TestGetTargetDirectory:
    def test_get_target_directory_from_env(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_templates = os.path.join(tmpdir, "environment_templates")
            os.makedirs(env_templates)
            with patch.dict(os.environ, {"TARGET_DIRECTORY": tmpdir}):
                result = get_target_directory()
                assert result == env_templates

    def test_get_target_directory_not_found(self):
        with tempfile.TemporaryDirectory() as tmpdir, patch.dict(os.environ, {"TARGET_DIRECTORY": tmpdir}):
            with pytest.raises(SystemExit) as exc_info:
                get_target_directory()
            assert exc_info.value.code == 1


class TestEnvironmentConfig:
    @pytest.fixture
    def sample_config_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "environment.yaml"
            config_data = {
                "name": "test-environment",
                "image": "ubuntu:22.04",
                "summary": "A test environment",
                "description": "This is a test environment for unit testing",
                "visibility": "private",
                "tags": ["test", "ci"],
                "supportedClusters": ["spark", "ray"],
                "dockerfileInstructions": "RUN apt-get update",
                "preSetupScript": "echo 'pre-setup'",
                "postSetupScript": "echo 'post-setup'",
                "preRunScript": "echo 'pre-run'",
                "postRunScript": "echo 'post-run'",
                "environmentVariables": [{"name": "FOO", "value": "bar"}],
            }
            with open(config_path, "w") as f:
                yaml.dump(config_data, f)
            yield config_path

    def test_parse_config_file(self, sample_config_file):
        ec = EnvironmentConfig(environment_config_location=sample_config_file)
        ec.parse_config_file()

        assert ec.name == "test-environment"
        assert ec.base_image == "ubuntu:22.04"
        assert ec.summary == "A test environment"
        assert ec.description == "This is a test environment for unit testing"
        assert ec.visibility == "Private"
        assert "test" in ec.tags
        assert "ci" in ec.tags
        assert "Spark" in ec.supported_clusters
        assert "Ray" in ec.supported_clusters
        assert ec.dockerfile_instructions == "RUN apt-get update"
        assert ec.pre_setup_script == "echo 'pre-setup'"
        assert ec.post_setup_script == "echo 'post-setup'"
        assert ec.pre_run_script == "echo 'pre-run'"
        assert ec.post_run_script == "echo 'post-run'"

    def test_compute_config_file_hash(self, sample_config_file):
        ec = EnvironmentConfig(environment_config_location=sample_config_file)
        ec.compute_config_file_hash()

        assert ec.config_file_hash is not None
        assert len(ec.config_file_hash) == 64  # SHA256 hex digest length

    def test_visibility_normalization(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "environment.yaml"

            # Test "organisation" spelling gets normalized
            config_data = {"name": "test", "visibility": "organisation"}
            with open(config_path, "w") as f:
                yaml.dump(config_data, f)

            ec = EnvironmentConfig(environment_config_location=config_path)
            ec.parse_config_file()
            assert ec.visibility == "Private"  # Falls back because no organizationOwnerId

    def test_invalid_cluster_type_filtered(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "environment.yaml"
            config_data = {
                "name": "test",
                "supportedClusters": ["spark", "invalid_cluster", "ray"],
            }
            with open(config_path, "w") as f:
                yaml.dump(config_data, f)

            ec = EnvironmentConfig(environment_config_location=config_path)
            ec.parse_config_file()

            assert "Spark" in ec.supported_clusters
            assert "Ray" in ec.supported_clusters
            assert "invalid_cluster" not in ec.supported_clusters
            assert "Invalid_Cluster" not in ec.supported_clusters

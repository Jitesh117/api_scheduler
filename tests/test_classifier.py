"""Unit tests for classifier.py

Pure logic tests — no DB, no HTTP.
These run instantly and should never be skipped.
"""
import pytest
import httpx

from app.models import ErrorClass, RunStatus
from app.scheduler.classifier import (
    classify_exception,
    classify_status_code,
    error_class_to_run_status,
    is_retryable,
    RETRYABLE_ERRORS,
)


class TestClassifyException:

    def test_connect_timeout(self):
        exc = httpx.ConnectTimeout("timed out")
        assert classify_exception(exc) == ErrorClass.TIMEOUT

    def test_read_timeout(self):
        exc = httpx.ReadTimeout("read timed out")
        assert classify_exception(exc) == ErrorClass.TIMEOUT

    def test_write_timeout(self):
        exc = httpx.WriteTimeout("write timed out")
        assert classify_exception(exc) == ErrorClass.TIMEOUT

    def test_generic_timeout(self):
        exc = httpx.TimeoutException("timeout")
        assert classify_exception(exc) == ErrorClass.TIMEOUT

    def test_dns_error_name_not_known(self):
        exc = httpx.ConnectError("Name or service not known")
        assert classify_exception(exc) == ErrorClass.DNS_ERROR

    def test_dns_error_nodename(self):
        exc = httpx.ConnectError("nodename nor servname provided, or not known")
        assert classify_exception(exc) == ErrorClass.DNS_ERROR

    def test_dns_error_failed_to_resolve(self):
        exc = httpx.ConnectError("Failed to resolve 'nonexistent.example.com'")
        assert classify_exception(exc) == ErrorClass.DNS_ERROR

    def test_connection_refused(self):
        exc = httpx.ConnectError("Connection refused")
        assert classify_exception(exc) == ErrorClass.CONNECTION_ERROR

    def test_remote_protocol_error(self):
        exc = httpx.RemoteProtocolError("peer closed connection")
        assert classify_exception(exc) == ErrorClass.CONNECTION_ERROR

    def test_generic_request_error(self):
        exc = httpx.RequestError("something went wrong")
        assert classify_exception(exc) == ErrorClass.CONNECTION_ERROR

    def test_unknown_exception_defaults_to_connection_error(self):
        exc = ValueError("unexpected")
        assert classify_exception(exc) == ErrorClass.CONNECTION_ERROR


class TestClassifyStatusCode:

    def test_200_is_success(self):
        assert classify_status_code(200) is None

    def test_201_is_success(self):
        assert classify_status_code(201) is None

    def test_301_is_success(self):
        assert classify_status_code(301) is None

    def test_400_is_client_error(self):
        assert classify_status_code(400) == ErrorClass.CLIENT_ERROR

    def test_401_is_client_error(self):
        assert classify_status_code(401) == ErrorClass.CLIENT_ERROR

    def test_404_is_client_error(self):
        assert classify_status_code(404) == ErrorClass.CLIENT_ERROR

    def test_422_is_client_error(self):
        assert classify_status_code(422) == ErrorClass.CLIENT_ERROR

    def test_429_is_server_error(self):
        assert classify_status_code(429) == ErrorClass.SERVER_ERROR

    def test_500_is_server_error(self):
        assert classify_status_code(500) == ErrorClass.SERVER_ERROR

    def test_502_is_server_error(self):
        assert classify_status_code(502) == ErrorClass.SERVER_ERROR

    def test_503_is_server_error(self):
        assert classify_status_code(503) == ErrorClass.SERVER_ERROR


class TestRetryLogic:

    def test_server_error_is_retryable(self):
        assert is_retryable(ErrorClass.SERVER_ERROR) is True

    def test_timeout_is_retryable(self):
        assert is_retryable(ErrorClass.TIMEOUT) is True

    def test_connection_error_is_retryable(self):
        assert is_retryable(ErrorClass.CONNECTION_ERROR) is True

    def test_client_error_not_retryable(self):
        assert is_retryable(ErrorClass.CLIENT_ERROR) is False

    def test_dns_error_not_retryable(self):
        assert is_retryable(ErrorClass.DNS_ERROR) is False

    def test_worker_crash_not_retryable(self):
        assert is_retryable(ErrorClass.WORKER_CRASH) is False


class TestErrorClassToRunStatus:

    def test_timeout_maps_to_timed_out(self):
        assert error_class_to_run_status(ErrorClass.TIMEOUT) == RunStatus.TIMED_OUT

    def test_server_error_maps_to_failed(self):
        assert error_class_to_run_status(ErrorClass.SERVER_ERROR) == RunStatus.FAILED

    def test_client_error_maps_to_failed(self):
        assert error_class_to_run_status(ErrorClass.CLIENT_ERROR) == RunStatus.FAILED

    def test_dns_error_maps_to_failed(self):
        assert error_class_to_run_status(ErrorClass.DNS_ERROR) == RunStatus.FAILED

    def test_connection_error_maps_to_failed(self):
        assert error_class_to_run_status(ErrorClass.CONNECTION_ERROR) == RunStatus.FAILED
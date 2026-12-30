*** Settings ***
Library    SSHLibrary
Library    Collections
Suite Teardown    Stop JMAP fixture

*** Variables ***
${HOST}           admin.ns8-ci.test
${FIXTURE_KEY}    fixture-only-admin-key
${PROVIDER_ID}    inbuxa9001
${MAIL_DOMAIN}    ns8-ci.test
${SCENARIO}       install
${UPGRADE_BASE}   ghcr.io/geniusdynamics/inbuxa-admin:1.0.0-testing.1@sha256:457f42de6806cb25d0dc58126b870e77c561bd0f39e1453cc5c4f485b94becab
${REPLICA_HOST}   replica.ns8-ci.test
${fixture_dir}    ${EMPTY}

*** Keywords ***
Run successfully
    [Arguments]    ${command}
    ${out}    ${err}    ${rc} =    Execute Command    ${command}    return_stderr=True    return_rc=True
    Should Be Equal As Integers    ${rc}    0    ${err}\n${out}
    RETURN    ${out}

Run action
    [Arguments]    ${action}    ${data}={}
    ${output} =    Run successfully    api-cli run module/${module_id}/${action} --data '${data}'
    ${parsed} =    Evaluate    json.loads($output)    modules=json
    RETURN    ${parsed}

Start JMAP fixture
    ${directory} =    Run successfully    mktemp -d
    Set Suite Variable    ${fixture_dir}    ${directory}
    Put File    ${CURDIR}/jmap_fixture.py    ${fixture_dir}/jmap_fixture.py
    Run successfully
    ...    openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext subjectAltName=IP:127.0.0.1 -keyout ${fixture_dir}/fixture.key -out ${fixture_dir}/fixture.crt
    Run successfully
    ...    if command -v update-ca-trust >/dev/null; then cp ${fixture_dir}/fixture.crt /etc/pki/ca-trust/source/anchors/inbuxa-admin-ci.crt && update-ca-trust; else cp ${fixture_dir}/fixture.crt /usr/local/share/ca-certificates/inbuxa-admin-ci.crt && update-ca-certificates; fi
    Run successfully
    ...    nohup python3 ${fixture_dir}/jmap_fixture.py ${fixture_dir} </dev/null >${fixture_dir}/fixture.log 2>&1 & echo $! >${fixture_dir}/pid
    ${port} =    Wait Until Keyword Succeeds    30 sec    1 sec    Run successfully    cat ${fixture_dir}/port
    Set Suite Variable    ${server_url}    https://127.0.0.1:${port.strip()}

Stop JMAP fixture
    IF    $fixture_dir
        Remove JMAP record
        Execute Command    if test -f ${fixture_dir}/pid; then kill $(cat ${fixture_dir}/pid); fi
        Execute Command
        ...    if command -v update-ca-trust >/dev/null; then rm -f /etc/pki/ca-trust/source/anchors/inbuxa-admin-ci.crt && update-ca-trust; else rm -f /usr/local/share/ca-certificates/inbuxa-admin-ci.crt && update-ca-certificates; fi
        Execute Command    rm -rf '${fixture_dir}'
    END

Remove JMAP record
    Run successfully    redis-cli DEL module/${PROVIDER_ID}/srv/http/jmap module/${PROVIDER_ID}/ui_name
    Run successfully    redis-cli HDEL cluster/module_uuid ${PROVIDER_ID}
    Run successfully    redis-cli HDEL cluster/module_node ${PROVIDER_ID}

Console responds with configured origin
    ${body} =    Run successfully
    ...    curl -kfsS --max-time 10 --resolve ${HOST}:443:127.0.0.1 https://${HOST}/
    Should Contain    ${body}    <meta name="api-base-url" content="${server_url}">
    ${config} =    Run action    get-configuration
    Should Be True    ${config}[healthy]

Credential is private
    ${mode} =    Run successfully    runagent -m ${module_id} stat -c %a api_key
    Should Be Equal    ${mode}    600
    ${config} =    Run action    get-configuration
    Should Be True    ${config}[has_api_key]
    Dictionary Should Not Contain Key    ${config}    api_key
    Dictionary Should Not Contain Key    ${config}    recovery_admin
    ${json} =    Evaluate    json.dumps($config)    modules=json
    Should Not Contain    ${json}    ${FIXTURE_KEY}
    Run successfully
    ...    ! grep -qF '${FIXTURE_KEY}' <(runagent -m ${module_id} cat environment) && ! redis-cli HVALS module/${module_id}/environment | grep -qF '${FIXTURE_KEY}'

*** Test Cases ***
Install Inbuxa Admin
    Start JMAP fixture
    ${initial_image} =    Set Variable If    $SCENARIO == "update"    ${UPGRADE_BASE}    ${IMAGE_URL}
    ${output} =    Run successfully    add-module ${initial_image} 1
    # The add-module CLI uses api-cli --raw, which prints a Python mapping.
    ${module} =    Evaluate    ast.literal_eval($output)    modules=ast
    Set Suite Variable    ${module_id}    ${module}[module_id]
    ${config} =    Run action    get-configuration
    Should Not Be True    ${config}[configured]
    Should Not Be True    ${config}[has_api_key]

Configure with a discovered JMAP provider
    # Inbuxa Server publishes under the inbuxa<N> image-derived ID. This
    # fixture has the same Redis record but no agent or callable actions.
    ${uuid} =    Run successfully    cat /proc/sys/kernel/random/uuid
    ${port} =    Evaluate    $server_url.rsplit(":", 1)[1]
    Run successfully    redis-cli HSET cluster/module_uuid ${PROVIDER_ID} ${uuid}
    Run successfully    redis-cli HSET cluster/module_node ${PROVIDER_ID} 1
    Run successfully    redis-cli SET module/${PROVIDER_ID}/ui_name 'Fixture Inbuxa Server'
    Run successfully
    ...    redis-cli HSET module/${PROVIDER_ID}/srv/http/jmap module_id ${PROVIDER_ID} module_uuid ${uuid} node 1 url ${server_url} host 127.0.0.1 port ${port} mail_hostname mail.${MAIL_DOMAIN} mail_domain ${MAIL_DOMAIN} oauth_client_id ihasmail-inbuxa admin_url https://${HOST}
    ${authorizations} =    Run successfully    redis-cli SMEMBERS cluster/authorizations/module/${module_id}
    # Core adds self-administration on install. Redis sets are unordered.
    ${expected} =    Evaluate    {"traefik@node:routeadm", "self:selfadm"}
    ${grants} =    Evaluate    set($authorizations.splitlines())
    Should Be Equal    ${grants}    ${expected}
    ${provider_reader} =    Run successfully    redis-cli EXISTS module/${PROVIDER_ID}/roles/reader
    Should Be Equal    ${provider_reader}    0
    ${defaults} =    Run action    get-defaults
    ${provider} =    Evaluate    {entry["module_id"]: entry for entry in $defaults["servers"]}[$PROVIDER_ID]
    Should Be Equal    ${provider}[module_uuid]    ${uuid}
    Should Be Equal    ${provider}[label]    Fixture Inbuxa Server
    Should Be Equal    ${provider}[url]    ${server_url}
    Should Contain    ${provider}[domains]    ${MAIL_DOMAIN}
    Run action    configure-module    {"host":"${HOST}","server_mode":"discovered","mail_server":"${uuid}"}
    ${config} =    Run action    get-configuration
    Should Be Equal    ${config}[mail_server]    ${uuid}
    Should Be Equal    ${config}[server_url]    ${server_url}
    Remove JMAP record
    ${config} =    Run action    get-configuration
    Should Be Equal    ${config}[pairing_state]    provider_changed

Configure manually and serve the console
    Run action    configure-module
    ...    {"host":"${HOST}","server_mode":"manual","api_base_url":"${server_url}","pairing_mode":"api_key"}
    Wait Until Keyword Succeeds    2 min    5 sec    Console responds with configured origin

Import a write-only credential and pair
    Run successfully
    ...    printf '%s\\n' '${FIXTURE_KEY}' | runagent -m ${module_id} inbuxa-admin-credential api_key
    Credential is private
    ${result} =    Run action    pair-server
    Should Be Equal    ${result}[pairing_state]    paired

Upgrade a paired standalone instance
    Skip If    $SCENARIO != "update"    Clean-install scenario
    Run successfully
    ...    api-cli run cluster/update-module --data '{"module_url":"${IMAGE_URL}","instances":["${module_id}"],"force":true}'
    Wait Until Keyword Succeeds    2 min    5 sec    Console responds with configured origin
    ${config} =    Run action    get-configuration
    Should Not Be True    ${config}[replica]
    Should Be Equal    ${config}[pairing_state]    paired
    Credential is private
    ${result} =    Run action    pair-server
    Should Be Equal    ${result}[pairing_state]    paired

Serve a replica without changing the registered console
    ${original} =    Set Variable    ${module_id}
    ${output} =    Run successfully    add-module ${IMAGE_URL} 1
    ${replica} =    Evaluate    ast.literal_eval($output)["module_id"]    modules=ast
    Set Suite Variable    ${module_id}    ${replica}
    TRY
        Run action    configure-module
        ...    {"host":"${REPLICA_HOST}","admin_url":"https://${HOST}","server_mode":"manual","server_url":"${server_url}","replica":true}
        ${result} =    Run action    pair-server
        Should Be Equal    ${result}[pairing_state]    cors_verified
        ${config} =    Run action    get-configuration
        Should Be True    ${config}[replica]
        Should Not Be True    ${config}[has_api_key]
        ${refusal}    ${rc} =    Execute Command
        ...    api-cli run module/${module_id}/pair-server --data '{"replace":true}' 2>&1
        ...    return_rc=True
        Should Not Be Equal As Integers    ${rc}    0
        Should Contain    ${refusal}    replica_read_only
        ${headers} =    Run successfully
        ...    curl -kfSsI --max-time 10 --resolve ${REPLICA_HOST}:443:127.0.0.1 https://${REPLICA_HOST}/oauth/callback
        Should Contain    ${headers}    200
    FINALLY
        Set Suite Variable    ${module_id}    ${original}
        Run successfully    remove-module --no-preserve ${replica}
    END
    Console responds with configured origin

Back up and restore console settings and credentials
    ${raw} =    Run successfully    api-cli run cluster/list-cluster-backup-endpoints
    ${endpoint} =    Evaluate    json.loads($raw)["endpoints"][0]["url"]    modules=json
    ${raw} =    Run successfully
    ...    api-cli run cluster/add-backup-repository --data '{"name":"inbuxa-admin-test","provider":"cluster","url":"${endpoint}","password":"","parameters":{}}'
    ${repository} =    Evaluate    json.loads($raw)["id"]    modules=json
    ${raw} =    Run successfully
    ...    api-cli run cluster/add-backup --data '{"name":"inbuxa-admin-test","repository":"${repository}","schedule":"daily","retention":1,"instances":["${module_id}"],"enabled":true}'
    ${backup_id} =    Evaluate    int($raw)
    Run successfully    api-cli run cluster/run-backup --data '{"id":${backup_id}}'
    ${uuid} =    Run successfully    runagent -m ${module_id} printenv MODULE_UUID
    ${raw} =    Run successfully
    ...    api-cli run cluster/restore-module --data '{"repository":"${repository}","path":"inbuxa-admin/${uuid}","snapshot":"","node":1,"replace":true}'
    ${result} =    Evaluate    json.loads($raw)    modules=json
    Set Suite Variable    ${module_id}    ${result}[module_id]
    Credential is private
    Wait Until Keyword Succeeds    2 min    5 sec    Console responds with configured origin
    ${config} =    Run action    get-configuration
    Should Be Equal    ${config}[pairing_state]    paired

Remove Inbuxa Admin
    Run successfully    remove-module --no-preserve ${module_id}

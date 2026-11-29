pipeline {
    agent { label 'docker-builder' }
    options {
        disableConcurrentBuilds()
        skipDefaultCheckout(true)
    }
    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.SOURCE_COMMIT = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
                    def action = params.ACTION ?: 'DEPLOY'
                    def tag = params.IMAGE_TAG?.trim() ?: 'BUILD_NEW'
                    if (!(action in ['DEPLOY', 'ROLLBACK'])) {
                        error('Invalid ACTION')
                    }
                    if (tag == 'BUILD_NEW') {
                        if (action == 'ROLLBACK') {
                            error('Select an existing image tag for rollback')
                        }
                        env.BUILD_NEW_IMAGE = 'true'
                        env.RELEASE_TAG = "${env.SOURCE_COMMIT.take(12)}-${env.BUILD_NUMBER}"
                    } else {
                        if (!(tag ==~ /[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}/)) {
                            error('Invalid image tag')
                        }
                        env.BUILD_NEW_IMAGE = 'false'
                        env.RELEASE_TAG = tag
                    }
                    env.RELEASE_IMAGE = "kube-ops-ai:${env.RELEASE_TAG}"
                    currentBuild.description = "${action}: ${env.RELEASE_TAG}"
                }
            }
        }
        stage('Check environment') {
            steps {
                sh '''
                    docker version
                    command -v flock
                    command -v python3
                    test -d /opt/kube-ops-releases
                    test -f scripts/release.sh
                '''
                script {
                    if (env.BUILD_NEW_IMAGE == 'false') {
                        sh 'docker image inspect "$RELEASE_IMAGE" >/dev/null'
                        // Record image provenance, rather than the deployment script commit.
                        env.SOURCE_COMMIT = sh(
                            script: 'docker image inspect --format \'{{with .Config.Labels}}{{index . "org.opencontainers.image.revision"}}{{end}}\' "$RELEASE_IMAGE"',
                            returnStdout: true
                        ).trim()
                    } else {
                        def exists = sh(
                            script: 'docker image inspect "$RELEASE_IMAGE" >/dev/null 2>&1',
                            returnStatus: true
                        )
                        if (exists == 0) {
                            error('Generated image tag already exists; retry as a new build')
                        }
                    }
                }
            }
        }
        stage('Check Python') {
            when { expression { env.BUILD_NEW_IMAGE == 'true' } }
            steps {
                sh '''
                    docker run --rm \
                      --mount "type=bind,src=$WORKSPACE/app,dst=/src,readonly" \
                      python:3.12-slim \
                      python -c "import ast,pathlib; files=list(pathlib.Path('/src').rglob('*.py')); [ast.parse(p.read_text(encoding='utf-8'), filename=str(p)) for p in files]; print('Python syntax OK:', len(files))"
                '''
            }
        }
        stage('Build image') {
            when { expression { env.BUILD_NEW_IMAGE == 'true' } }
            steps {
                sh '''
                    docker build \
                      --build-arg APP_VERSION="$RELEASE_TAG" \
                      --label "org.opencontainers.image.revision=$SOURCE_COMMIT" \
                      -t "$RELEASE_IMAGE" .
                '''
            }
        }
        stage('Release') {
            steps {
                withEnv(["ACTION=${params.ACTION ?: 'DEPLOY'}"]) {
                    sh 'bash scripts/release.sh "$RELEASE_IMAGE"'
                }
            }
        }
    }
    post {
        success { echo "Release verified: ${env.RELEASE_IMAGE}" }
        failure { echo 'Release failed. Check the stage log and recovery result.' }
    }
}

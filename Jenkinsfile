pipeline {
    agent { label 'docker-builder' }

    options {
        disableConcurrentBuilds()
        skipDefaultCheckout(true)
    }

    parameters {
        choice(
            name: 'ACTION',
            choices: ['DEPLOY', 'ROLLBACK'],
            description: 'DEPLOY 构建发布；ROLLBACK 部署已有镜像'
        )
        string(
            name: 'IMAGE_TAG',
            defaultValue: '',
            description: '回滚时必填，例如 abc123456789-12'
        )
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.SOURCE_COMMIT = sh(
                        script: 'git rev-parse HEAD',
                        returnStdout: true
                    ).trim()

                    if (params.ACTION == 'ROLLBACK') {
                        def tag = params.IMAGE_TAG.trim()

                        if (!(tag ==~ /[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}/)) {
                            error('请填写有效的回滚镜像标签')
                        }

                        env.RELEASE_TAG = tag
                    } else {
                        env.RELEASE_TAG =
                            "${env.SOURCE_COMMIT.take(12)}-${env.BUILD_NUMBER}"
                    }

                    env.RELEASE_IMAGE = "kube-ops-ai:${env.RELEASE_TAG}"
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
            }
        }

        stage('Check Python') {
            when {
                expression { params.ACTION == 'DEPLOY' }
            }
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
            when {
                expression { params.ACTION == 'DEPLOY' }
            }
            steps {
                sh '''
                    docker build \
                      --build-arg APP_VERSION="$RELEASE_TAG" \
                      -t "$RELEASE_IMAGE" .
                '''
            }
        }

        stage('Release') {
            steps {
                withEnv(["ACTION=${params.ACTION}"]) {
                    sh 'bash scripts/release.sh "$RELEASE_IMAGE"'
                }
            }
        }
    }

    post {
        success {
            echo "发布验证通过：${env.RELEASE_IMAGE}"
        }
        failure {
            echo '发布失败，请查看日志及旧版本恢复结果'
        }
    }
}

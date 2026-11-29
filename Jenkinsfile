pipeline {
    agent any

    triggers {
        // Check GitHub for new commits every 2 minutes
        pollSCM('H/2 * * * *')
    }

    environment {
        APP_HOST        = 'deploy@CHANGE-ME-APP-PRIVATE-IP'
        ARTIFACT_BUCKET = 'CHANGE-ME-ARTIFACTS-BUCKET'
        BUILD_FILE      = "educloud-${env.BUILD_NUMBER}.tar.gz"
    }

    options {
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }

    stages {
        stage('Setup') {
            steps {
                sh '''
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install --quiet -r requirements.txt -r requirements-dev.txt
                '''
            }
        }
        stage('Lint') {
            steps { sh '. .venv/bin/activate && flake8 app tests' }
        }
        stage('Unit Tests') {
            steps { sh '. .venv/bin/activate && pytest -v' }
        }
        stage('Package') {
            steps {
                sh '''
                    echo "$BUILD_NUMBER" > VERSION
                    tar --exclude=.venv --exclude=.git --exclude=instance \
                        --exclude=__pycache__ --exclude=.pytest_cache \
                        -czf "/tmp/$BUILD_FILE" .
                '''
            }
        }
        stage('Publish Artifact to S3') {
            steps {
                sh 'aws s3 cp "/tmp/$BUILD_FILE" "s3://$ARTIFACT_BUCKET/builds/$BUILD_FILE" --only-show-errors'
            }
        }
        stage('Deploy to Idle Slot') {
            steps {
                sh '''
                    scp -o StrictHostKeyChecking=accept-new deploy/scripts/*.sh "$APP_HOST:/opt/educloud/scripts/"
                    ssh "$APP_HOST" "chmod 750 /opt/educloud/scripts/*.sh && /opt/educloud/scripts/deploy.sh $BUILD_NUMBER $ARTIFACT_BUCKET"
                '''
            }
        }
        stage('Staging Health Check') {
            steps { sh 'ssh "$APP_HOST" /opt/educloud/scripts/healthcheck.sh idle' }
        }
        stage('Approval') {
            steps {
                timeout(time: 15, unit: 'MINUTES') {
                    input message: 'New version is on STAGING (port 8080). Send live traffic to it?', ok: 'Go Live'
                }
            }
        }
        stage('Switch Traffic (Blue-Green)') {
            steps {
                sh 'ssh "$APP_HOST" /opt/educloud/scripts/switch.sh'
                script { env.SWITCHED = 'true' }
            }
        }
        stage('Production Smoke Test') {
            steps { sh 'ssh "$APP_HOST" /opt/educloud/scripts/smoketest.sh $BUILD_NUMBER' }
        }
    }

    post {
        success {
            echo "Build ${env.BUILD_NUMBER} is LIVE."
        }
        failure {
            script {
                if (env.SWITCHED == 'true') {
                    echo 'Live check failed after switching - rolling back automatically.'
                    sh 'ssh "$APP_HOST" /opt/educloud/scripts/rollback.sh'
                } else {
                    echo 'Pipeline failed before going live - users were never affected.'
                }
            }
        }
        always {
            sh 'rm -f "/tmp/$BUILD_FILE"'
        }
    }
}